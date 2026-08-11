"""End-to-end API behaviour: auth, tracking, geo-fencing, SOS and dashboard."""
from __future__ import annotations

import uuid

from tests.conftest import auth_header, register

INSIDE_RESTRICTED = {"lat": 13.10, "lng": 80.30}
SAFE_POINT = {"lat": 13.0827, "lng": 80.2707}


# -------------------------------------------------------------------- system
def test_health_is_public(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert body["model_version"]


# ---------------------------------------------------------------------- auth
def test_register_issues_token_and_digital_id(client):
    data = register(client, f"new-{uuid.uuid4().hex[:8]}@test.com")
    assert data["access_token"]
    assert data["user"]["role"] == "tourist"
    assert data["user"]["profile"]["digital_id"]


def test_authority_registration_has_no_tourist_profile(client):
    data = register(client, f"auth-{uuid.uuid4().hex[:8]}@test.com", role="authority")
    assert data["user"]["role"] == "authority"
    assert data["user"]["profile"] is None


def test_duplicate_email_is_rejected(client):
    email = f"dupe-{uuid.uuid4().hex[:8]}@test.com"
    register(client, email)
    response = client.post(
        "/api/auth/register",
        json={"email": email, "password": "secret123", "full_name": "Copy"},
    )
    assert response.status_code == 409


def test_login_with_wrong_password_is_rejected(client, tourist):
    response = client.post(
        "/api/auth/login",
        json={"email": tourist["user"]["email"], "password": "wrong-password"},
    )
    assert response.status_code == 401


def test_login_returns_a_working_token(client, tourist):
    response = client.post(
        "/api/auth/login",
        json={"email": tourist["user"]["email"], "password": "secret123"},
    )
    assert response.status_code == 200
    token = response.json()["access_token"]
    me = client.get("/api/auth/me", headers=auth_header(token))
    assert me.status_code == 200
    assert me.json()["email"] == tourist["user"]["email"]


def test_protected_routes_require_a_token(client):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/alerts").status_code == 401
    assert client.get("/api/auth/me", headers=auth_header("not-a-jwt")).status_code == 401


def test_short_password_is_rejected(client):
    response = client.post(
        "/api/auth/register",
        json={"email": "short@test.com", "password": "abc", "full_name": "Short"},
    )
    assert response.status_code == 422


# ------------------------------------------------------------------ tracking
def test_ping_returns_a_scored_assessment(client, tourist, hospital):
    response = client.post(
        "/api/tracking/ping",
        json={**SAFE_POINT, "battery_pct": 90, "speed_kmh": 4},
        headers=auth_header(tourist["access_token"]),
    )
    assert response.status_code == 201
    body = response.json()
    assert 0.0 <= body["risk_score"] <= 1.0
    assert body["risk_level"] in {"safe", "caution", "high", "critical"}
    assert body["safety_score"] == int(round((1 - body["risk_score"]) * 100))
    assert body["recommendations"]
    assert body["factors"]["top_factors"] is not None


def test_ping_inside_restricted_zone_is_critical_and_alerts(
    client, tourist, restricted_zone, hospital
):
    token = tourist["access_token"]
    response = client.post(
        "/api/tracking/ping",
        json={**INSIDE_RESTRICTED, "battery_pct": 40},
        headers=auth_header(token),
    )
    body = response.json()

    assert restricted_zone.id in [z["id"] for z in body["zones"]]
    # Being inside a restricted fence is always at least HIGH; whether it tips
    # to CRITICAL depends on the hour, so do not pin the exact level here.
    assert body["risk_level"] in {"high", "critical"}
    assert body["factors"]["features"]["zone_risk"] == 0.95

    kinds = {a["alert_type"] for a in body["alerts"]}
    assert "geofence_entry" in kinds
    entry = next(a for a in body["alerts"] if a["alert_type"] == "geofence_entry")
    assert entry["severity"] == "critical"
    assert "RESTRICTED" in entry["message"]


def test_geofence_entry_fires_once_then_exit_is_recorded(
    client, tourist, restricted_zone, hospital
):
    token = tourist["access_token"]

    first = client.post(
        "/api/tracking/ping", json=INSIDE_RESTRICTED, headers=auth_header(token)
    ).json()
    assert any(a["alert_type"] == "geofence_entry" for a in first["alerts"])

    # Still inside — the entry alert must not repeat.
    second = client.post(
        "/api/tracking/ping",
        json={"lat": 13.1005, "lng": 80.3005},
        headers=auth_header(token),
    ).json()
    assert not any(a["alert_type"] == "geofence_entry" for a in second["alerts"])

    # Leaving a restricted zone is itself newsworthy.
    third = client.post(
        "/api/tracking/ping", json=SAFE_POINT, headers=auth_header(token)
    ).json()
    assert any(a["alert_type"] == "geofence_exit" for a in third["alerts"])
    assert third["zones"] == []


def test_history_is_returned_in_chronological_order(client, tourist, hospital):
    token = tourist["access_token"]
    for lng in (80.270, 80.271, 80.272):
        client.post(
            "/api/tracking/ping", json={"lat": 13.08, "lng": lng}, headers=auth_header(token)
        )

    history = client.get("/api/tracking/history", headers=auth_header(token)).json()
    assert len(history) >= 3
    stamps = [p["recorded_at"] for p in history]
    assert stamps == sorted(stamps)


def test_tourist_cannot_read_another_tourists_track(client, tourist, hospital):
    other = register(client, f"other-{uuid.uuid4().hex[:8]}@test.com")
    client.post(
        "/api/tracking/ping", json=SAFE_POINT, headers=auth_header(other["access_token"])
    )
    response = client.get(
        f"/api/tracking/history/{other['user']['id']}",
        headers=auth_header(tourist["access_token"]),
    )
    assert response.status_code == 403


def test_authority_can_read_any_track(client, tourist, authority, hospital):
    client.post(
        "/api/tracking/ping", json=SAFE_POINT, headers=auth_header(tourist["access_token"])
    )
    response = client.get(
        f"/api/tracking/history/{tourist['user']['id']}",
        headers=auth_header(authority["access_token"]),
    )
    assert response.status_code == 200


def test_authority_cannot_submit_a_ping(client, authority):
    response = client.post(
        "/api/tracking/ping", json=SAFE_POINT, headers=auth_header(authority["access_token"])
    )
    assert response.status_code == 403


def test_invalid_coordinates_are_rejected(client, tourist):
    response = client.post(
        "/api/tracking/ping",
        json={"lat": 200, "lng": 500},
        headers=auth_header(tourist["access_token"]),
    )
    assert response.status_code == 422


# ------------------------------------------------------------------ geofence
def test_only_authority_may_create_a_zone(client, tourist, authority):
    payload = {
        "name": "Officer Zone",
        "category": "high_risk",
        "shape": "circle",
        "center_lat": 13.2,
        "center_lng": 80.4,
        "radius_m": 900,
    }
    assert (
        client.post("/api/zones", json=payload, headers=auth_header(tourist["access_token"])).status_code
        == 403
    )
    response = client.post(
        "/api/zones", json=payload, headers=auth_header(authority["access_token"])
    )
    assert response.status_code == 201
    # Risk weight is derived from the category when not given explicitly.
    assert response.json()["risk_weight"] == 0.75


def test_zone_shape_is_validated(client, authority):
    header = auth_header(authority["access_token"])
    circle_without_radius = client.post(
        "/api/zones",
        json={"name": "Bad Circle", "shape": "circle", "center_lat": 13.0, "center_lng": 80.0},
        headers=header,
    )
    assert circle_without_radius.status_code == 422

    thin_polygon = client.post(
        "/api/zones",
        json={"name": "Bad Poly", "shape": "polygon", "polygon": [[13.0, 80.0], [13.1, 80.1]]},
        headers=header,
    )
    assert thin_polygon.status_code == 422


def test_zone_lookup_at_a_point(client, tourist, restricted_zone):
    response = client.get(
        f"/api/zones/at?lat={INSIDE_RESTRICTED['lat']}&lng={INSIDE_RESTRICTED['lng']}",
        headers=auth_header(tourist["access_token"]),
    )
    assert restricted_zone.id in [z["id"] for z in response.json()]


def test_updating_the_category_realigns_the_risk_weight(client, authority):
    header = auth_header(authority["access_token"])
    created = client.post(
        "/api/zones",
        json={
            "name": "Shifting Zone",
            "category": "caution",
            "shape": "circle",
            "center_lat": 12.5,
            "center_lng": 80.5,
            "radius_m": 400,
        },
        headers=header,
    ).json()
    assert created["risk_weight"] == 0.45

    updated = client.patch(
        f"/api/zones/{created['id']}", json={"category": "restricted"}, headers=header
    ).json()
    assert updated["risk_weight"] == 0.95


def test_zone_delete_requires_authority(client, tourist, authority):
    header = auth_header(authority["access_token"])
    zone = client.post(
        "/api/zones",
        json={
            "name": "Doomed Zone",
            "shape": "circle",
            "center_lat": 11.0,
            "center_lng": 79.0,
            "radius_m": 300,
        },
        headers=header,
    ).json()

    assert (
        client.delete(
            f"/api/zones/{zone['id']}", headers=auth_header(tourist["access_token"])
        ).status_code
        == 403
    )
    assert client.delete(f"/api/zones/{zone['id']}", headers=header).status_code == 204
    assert client.delete(f"/api/zones/{zone['id']}", headers=header).status_code == 404


# ------------------------------------------------------------------- the LBS
def test_nearby_services_are_sorted_by_distance(client, tourist, hospital):
    response = client.get(
        f"/api/services/nearby?lat={SAFE_POINT['lat']}&lng={SAFE_POINT['lng']}&limit=5",
        headers=auth_header(tourist["access_token"]),
    )
    assert response.status_code == 200
    services = response.json()
    assert services
    distances = [s["distance_m"] for s in services]
    assert distances == sorted(distances)


def test_nearby_services_filter_by_type_and_radius(client, tourist, hospital):
    header = auth_header(tourist["access_token"])
    typed = client.get(
        f"/api/services/nearby?lat={SAFE_POINT['lat']}&lng={SAFE_POINT['lng']}"
        "&service_type=hospital",
        headers=header,
    ).json()
    assert all(s["service_type"] == "hospital" for s in typed)

    far_away = client.get(
        "/api/services/nearby?lat=0&lng=0&max_distance_km=10", headers=header
    ).json()
    assert far_away == []


# -------------------------------------------------------------------- the SOS
def test_sos_lifecycle(client, tourist, authority, hospital):
    tourist_header = auth_header(tourist["access_token"])
    officer_header = auth_header(authority["access_token"])

    created = client.post(
        "/api/sos", json={**SAFE_POINT, "message": "Need help"}, headers=tourist_header
    )
    assert created.status_code == 201
    incident = created.json()
    assert incident["status"] == "open"
    assert incident["nearest_services"], "responders must be captured at SOS time"

    # A second concurrent SOS is refused.
    assert client.post("/api/sos", json=SAFE_POINT, headers=tourist_header).status_code == 409

    assert incident["id"] in [i["id"] for i in client.get("/api/sos/active", headers=officer_header).json()]

    dispatched = client.patch(
        f"/api/sos/{incident['id']}",
        json={"status": "dispatched", "response_notes": "Unit en route"},
        headers=officer_header,
    ).json()
    assert dispatched["status"] == "dispatched"
    assert dispatched["responder_id"] == authority["user"]["id"]

    resolved = client.patch(
        f"/api/sos/{incident['id']}", json={"status": "resolved"}, headers=officer_header
    ).json()
    assert resolved["status"] == "resolved"
    assert resolved["resolved_at"] is not None

    # Closing frees the tourist to raise a new one.
    assert client.post("/api/sos", json=SAFE_POINT, headers=tourist_header).status_code == 201


def test_tourist_can_stand_down_their_own_sos(client, hospital):
    tourist = register(client, f"sos-{uuid.uuid4().hex[:8]}@test.com")
    header = auth_header(tourist["access_token"])
    incident = client.post("/api/sos", json=SAFE_POINT, headers=header).json()

    cancelled = client.post(f"/api/sos/{incident['id']}/cancel", headers=header).json()
    assert cancelled["status"] == "cancelled"


def test_tourist_cannot_cancel_someone_elses_sos(client, tourist, hospital):
    other = register(client, f"victim-{uuid.uuid4().hex[:8]}@test.com")
    incident = client.post(
        "/api/sos", json=SAFE_POINT, headers=auth_header(other["access_token"])
    ).json()

    response = client.post(
        f"/api/sos/{incident['id']}/cancel", headers=auth_header(tourist["access_token"])
    )
    assert response.status_code == 403


def test_tourist_only_sees_their_own_incidents(client, tourist, hospital):
    other = register(client, f"priv-{uuid.uuid4().hex[:8]}@test.com")
    client.post("/api/sos", json=SAFE_POINT, headers=auth_header(other["access_token"]))

    mine = client.get("/api/sos", headers=auth_header(tourist["access_token"])).json()
    assert all(i["tourist_id"] == tourist["user"]["id"] for i in mine)


def test_only_authority_may_change_incident_status(client, tourist, hospital):
    incident = client.post(
        "/api/sos", json=SAFE_POINT, headers=auth_header(tourist["access_token"])
    ).json()
    response = client.patch(
        f"/api/sos/{incident['id']}",
        json={"status": "resolved"},
        headers=auth_header(tourist["access_token"]),
    )
    assert response.status_code == 403


# ------------------------------------------------------------------- alerts
def test_tourist_alert_feed_is_scoped_to_them(client, tourist, restricted_zone, hospital):
    other = register(client, f"noise-{uuid.uuid4().hex[:8]}@test.com")
    client.post(
        "/api/tracking/ping", json=INSIDE_RESTRICTED, headers=auth_header(other["access_token"])
    )
    client.post(
        "/api/tracking/ping",
        json=INSIDE_RESTRICTED,
        headers=auth_header(tourist["access_token"]),
    )

    mine = client.get("/api/alerts", headers=auth_header(tourist["access_token"])).json()
    assert mine
    assert all(a["tourist_id"] == tourist["user"]["id"] for a in mine)


def test_authority_can_acknowledge_an_alert(client, tourist, authority, restricted_zone, hospital):
    client.post(
        "/api/tracking/ping",
        json=INSIDE_RESTRICTED,
        headers=auth_header(tourist["access_token"]),
    )
    officer_header = auth_header(authority["access_token"])

    pending = client.get("/api/alerts?unacknowledged_only=true", headers=officer_header).json()
    assert pending

    acked = client.post(
        f"/api/alerts/{pending[0]['id']}/acknowledge", headers=officer_header
    ).json()
    assert acked["acknowledged"] is True


def test_tourist_cannot_acknowledge(client, tourist, authority, restricted_zone, hospital):
    client.post(
        "/api/tracking/ping",
        json=INSIDE_RESTRICTED,
        headers=auth_header(tourist["access_token"]),
    )
    pending = client.get(
        "/api/alerts?unacknowledged_only=true", headers=auth_header(authority["access_token"])
    ).json()
    response = client.post(
        f"/api/alerts/{pending[0]['id']}/acknowledge",
        headers=auth_header(tourist["access_token"]),
    )
    assert response.status_code == 403


# -------------------------------------------------------------------- trips
def test_filing_a_trip_deactivates_the_previous_one(client, tourist):
    header = auth_header(tourist["access_token"])
    itinerary = [{"name": "Marina", "lat": 13.05, "lng": 80.28}]

    first = client.post(
        "/api/trips", json={"destination": "Trip One", "itinerary": itinerary}, headers=header
    ).json()
    second = client.post(
        "/api/trips", json={"destination": "Trip Two", "itinerary": itinerary}, headers=header
    ).json()

    active = client.get("/api/trips/active", headers=header).json()
    assert active["id"] == second["id"] != first["id"]


def test_itinerary_stops_need_coordinates(client, tourist):
    response = client.post(
        "/api/trips",
        json={"destination": "Broken", "itinerary": [{"name": "No coords"}]},
        headers=auth_header(tourist["access_token"]),
    )
    assert response.status_code == 422


def test_route_deviation_raises_an_alert(client, hospital):
    tourist = register(client, f"strayer-{uuid.uuid4().hex[:8]}@test.com")
    header = auth_header(tourist["access_token"])
    client.post(
        "/api/trips",
        json={
            "destination": "Marina Only",
            "itinerary": [{"name": "Marina", "lat": 13.05, "lng": 80.28}],
        },
        headers=header,
    )

    # ~90 km away from the only planned stop.
    body = client.post(
        "/api/tracking/ping", json={"lat": 13.85, "lng": 80.28}, headers=header
    ).json()
    assert any(a["alert_type"] == "route_deviation" for a in body["alerts"])
    assert body["factors"]["features"]["route_deviation"] == 1.0


# ----------------------------------------------------------------- dashboard
def test_dashboard_is_authority_only(client, tourist):
    header = auth_header(tourist["access_token"])
    assert client.get("/api/dashboard/stats", headers=header).status_code == 403
    assert client.get("/api/dashboard/tourists", headers=header).status_code == 403
    assert client.get("/api/dashboard/model", headers=header).status_code == 403


def test_dashboard_lists_tourists_with_their_latest_reading(
    client, tourist, authority, restricted_zone, hospital
):
    client.post(
        "/api/tracking/ping",
        json=INSIDE_RESTRICTED,
        headers=auth_header(tourist["access_token"]),
    )
    rows = client.get(
        "/api/dashboard/tourists", headers=auth_header(authority["access_token"])
    ).json()

    row = next(r for r in rows if r["id"] == tourist["user"]["id"])
    assert row["risk_level"] in {"high", "critical"}
    assert row["safety_score"] < 50
    assert restricted_zone.name in row["active_zones"]
    assert row["is_stale"] is False


def test_dashboard_stats_shape(client, authority):
    stats = client.get(
        "/api/dashboard/stats", headers=auth_header(authority["access_token"])
    ).json()
    for key in (
        "total_tourists",
        "active_tourists",
        "open_incidents",
        "unacknowledged_alerts",
        "avg_safety_score",
        "risk_distribution",
    ):
        assert key in stats
    assert set(stats["risk_distribution"]) == {"safe", "caution", "high", "critical"}


def test_tourist_dossier(client, tourist, authority, restricted_zone, hospital):
    client.post(
        "/api/tracking/ping",
        json=INSIDE_RESTRICTED,
        headers=auth_header(tourist["access_token"]),
    )
    dossier = client.get(
        f"/api/dashboard/tourists/{tourist['user']['id']}",
        headers=auth_header(authority["access_token"]),
    ).json()

    assert dossier["tourist"]["id"] == tourist["user"]["id"]
    assert dossier["latest"]["risk_level"] in {"high", "critical"}
    assert dossier["track"]
    assert dossier["nearest_services"]
    assert restricted_zone.id in [z["id"] for z in dossier["current_zones"]]


def test_dossier_404s_for_an_unknown_tourist(client, authority):
    response = client.get(
        "/api/dashboard/tourists/999999", headers=auth_header(authority["access_token"])
    )
    assert response.status_code == 404


def test_model_endpoints_expose_the_live_weights(client, authority):
    header = auth_header(authority["access_token"])
    info = client.get("/api/dashboard/model", headers=header).json()
    assert info["training_samples"] > 0
    assert len(info["features"]) == 7

    features = client.get("/api/dashboard/model/features", headers=header).json()
    assert features["thresholds"]["critical"] == 0.75
    assert all("label" in f for f in features["features"])


def test_risk_simulation(client, authority, restricted_zone):
    result = client.post(
        "/api/dashboard/model/simulate",
        json={**INSIDE_RESTRICTED, "hour": 2, "speed_kmh": 0, "battery_pct": 10},
        headers=auth_header(authority["access_token"]),
    ).json()

    assert result["level"] == "critical"
    assert restricted_zone.id in [z["id"] for z in result["zones"]]
    assert result["top_factors"][0]["feature"] == "zone_risk"
