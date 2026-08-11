"""Core monitoring pipeline.

Every GPS ping runs through `process_ping`, which:

1. resolves the geo-fences containing the point and raises entry/exit alerts;
2. assembles the feature context and asks the AI model for a risk score;
3. runs the behavioural anomaly checks (inactivity, stillness, route deviation);
4. persists the ping with its explainable risk breakdown;
5. emits alerts and pushes the update to every connected authority console.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import (
    Alert,
    AlertType,
    GeoFence,
    LocationPing,
    RiskLevel,
    Severity,
    Trip,
    User,
    ZoneCategory,
    ZoneOccupancy,
    utcnow,
)
from . import geofence as gf
from . import lbs
from .geo import haversine_m
from .risk_engine import RiskAssessment, RiskContext, get_model

SEVERITY_FOR_LEVEL = {
    RiskLevel.SAFE: Severity.INFO,
    RiskLevel.CAUTION: Severity.WARNING,
    RiskLevel.HIGH: Severity.WARNING,
    RiskLevel.CRITICAL: Severity.CRITICAL,
}


def _aware(value: datetime | None) -> datetime | None:
    """SQLite hands back naive datetimes; normalise everything to UTC."""
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def last_ping(db: Session, tourist_id: int, before_id: int | None = None) -> LocationPing | None:
    stmt = (
        select(LocationPing)
        .where(LocationPing.tourist_id == tourist_id)
        .order_by(LocationPing.recorded_at.desc(), LocationPing.id.desc())
    )
    if before_id is not None:
        stmt = stmt.where(LocationPing.id != before_id)
    return db.scalars(stmt.limit(1)).first()


def active_trip(db: Session, tourist_id: int) -> Trip | None:
    return db.scalars(
        select(Trip)
        .where(Trip.tourist_id == tourist_id, Trip.is_active.is_(True))
        .order_by(Trip.created_at.desc())
        .limit(1)
    ).first()


def itinerary_distance_m(trip: Trip | None, lat: float, lng: float) -> float | None:
    """Distance to the closest planned stop, or None when no plan is filed."""
    if trip is None or not trip.itinerary:
        return None
    distances = [
        haversine_m(lat, lng, float(stop["lat"]), float(stop["lng"]))
        for stop in trip.itinerary
        if isinstance(stop, dict) and stop.get("lat") is not None and stop.get("lng") is not None
    ]
    return min(distances) if distances else None


# ------------------------------------------------------------------ geo-fencing
def _sync_zone_occupancy(
    db: Session, tourist_id: int, inside: list[GeoFence], lat: float, lng: float
) -> tuple[list[GeoFence], list[GeoFence]]:
    """Diff the current fences against the stored ones; return (entered, exited)."""
    inside_ids = {z.id for z in inside}
    open_rows = list(
        db.scalars(
            select(ZoneOccupancy).where(
                ZoneOccupancy.tourist_id == tourist_id,
                ZoneOccupancy.is_inside.is_(True),
            )
        ).all()
    )
    previous_ids = {row.zone_id for row in open_rows}

    for row in open_rows:
        if row.zone_id not in inside_ids:
            row.is_inside = False
            row.exited_at = utcnow()

    entered = []
    for zone in inside:
        if zone.id not in previous_ids:
            db.add(ZoneOccupancy(tourist_id=tourist_id, zone_id=zone.id))
            entered.append(zone)

    exited_ids = previous_ids - inside_ids
    exited = (
        list(db.scalars(select(GeoFence).where(GeoFence.id.in_(exited_ids))).all())
        if exited_ids
        else []
    )
    return entered, exited


# ------------------------------------------------------------ anomaly detection
def detect_anomalies(
    db: Session,
    tourist: User,
    lat: float,
    lng: float,
    previous: LocationPing | None,
    recorded_at: datetime,
    trip: Trip | None,
) -> list[dict]:
    """Behavioural checks the risk score alone would not surface."""
    findings: list[dict] = []

    if previous is not None:
        prev_time = _aware(previous.recorded_at)
        gap_min = (recorded_at - prev_time).total_seconds() / 60.0
        moved_m = haversine_m(previous.lat, previous.lng, lat, lng)

        if gap_min >= settings.inactivity_threshold_minutes:
            findings.append(
                {
                    "type": AlertType.INACTIVITY,
                    "severity": Severity.WARNING,
                    "message": (
                        f"No location update from {tourist.full_name} for "
                        f"{int(gap_min)} minutes."
                    ),
                }
            )

        # A long gap with almost no movement can mean an incapacitated tourist.
        if gap_min >= 10 and moved_m < 25:
            findings.append(
                {
                    "type": AlertType.ANOMALY,
                    "severity": Severity.WARNING,
                    "message": (
                        f"{tourist.full_name} has not moved from this spot for "
                        f"{int(gap_min)} minutes."
                    ),
                }
            )

        # Implied speed far above any plausible ground transport hints at a
        # spoofed or glitching GPS fix.
        if gap_min > 0.2:
            implied_kmh = (moved_m / 1000.0) / (gap_min / 60.0)
            if implied_kmh > 200:
                findings.append(
                    {
                        "type": AlertType.ANOMALY,
                        "severity": Severity.WARNING,
                        "message": (
                            f"Implausible movement detected ({implied_kmh:.0f} km/h) — "
                            "possible GPS error or spoofing."
                        ),
                    }
                )

    deviation = itinerary_distance_m(trip, lat, lng)
    if deviation is not None and deviation > settings.route_deviation_metres:
        findings.append(
            {
                "type": AlertType.ROUTE_DEVIATION,
                "severity": Severity.WARNING,
                "message": (
                    f"{tourist.full_name} is {deviation / 1000:.1f} km away from every "
                    f"stop on the planned itinerary."
                ),
            }
        )

    return findings


# ------------------------------------------------------------- recommendations
def build_recommendations(
    assessment: RiskAssessment,
    zones: list[GeoFence],
    nearest: list[tuple],
    approaching: list[tuple[GeoFence, float]],
) -> list[str]:
    tips: list[str] = []

    for zone in zones:
        if zone.category == ZoneCategory.RESTRICTED:
            tips.append(f"You are inside a restricted area ({zone.name}). Leave immediately.")
        elif zone.category == ZoneCategory.HIGH_RISK:
            tips.append(f"{zone.name} is flagged high-risk. Stay alert and avoid isolated spots.")

    for zone, dist in approaching[:1]:
        tips.append(f"{zone.name} ({zone.category.value.replace('_', ' ')}) is {dist / 1000:.1f} km ahead.")

    features = assessment.features
    if features.get("night_factor", 0) > 0.4:
        tips.append("It is late — prefer well-lit main roads and share your live location.")
    if features.get("isolation", 0) > 0.6 and nearest:
        svc, dist = nearest[0]
        tips.append(
            f"Nearest help is {svc.name} ({svc.service_type.value.replace('_', ' ')}), "
            f"{dist / 1000:.1f} km away."
        )
    if features.get("battery_risk", 0) > 0.4:
        tips.append("Battery is low. Charge your device so tracking is not interrupted.")
    if features.get("inactivity", 0) > 0.5:
        tips.append("Your location has not updated recently. Check your network connection.")

    if not tips:
        tips.append("You are in a safe area. Keep tracking enabled and enjoy your visit.")
    return tips[:5]


# -------------------------------------------------------------------- pipeline
def process_ping(
    db: Session,
    tourist: User,
    lat: float,
    lng: float,
    *,
    accuracy_m: float | None = None,
    speed_kmh: float | None = None,
    battery_pct: float | None = None,
    recorded_at: datetime | None = None,
) -> dict:
    """Ingest one GPS sample and return the full assessment for the caller."""
    recorded_at = _aware(recorded_at) or datetime.now(timezone.utc)

    previous = last_ping(db, tourist.id)
    trip = active_trip(db, tourist.id)

    inside = gf.zones_containing(db, lat, lng)
    entered, exited = _sync_zone_occupancy(db, tourist.id, inside, lat, lng)

    gap_min = 0.0
    if previous is not None:
        prev_time = _aware(previous.recorded_at)
        gap_min = max(0.0, (recorded_at - prev_time).total_seconds() / 60.0)

    # Derive speed from the track when the device does not report it.
    effective_speed = speed_kmh
    if effective_speed is None and previous is not None and gap_min > 0.05:
        moved_km = haversine_m(previous.lat, previous.lng, lat, lng) / 1000.0
        effective_speed = moved_km / (gap_min / 60.0)

    nearest_m = lbs.nearest_distance_m(db, lat, lng)
    deviation_m = itinerary_distance_m(trip, lat, lng)

    ctx = RiskContext(
        zone_risk=gf.zone_risk_for(inside),
        hour_local=recorded_at.hour,
        nearest_service_m=nearest_m,
        speed_kmh=effective_speed if effective_speed is not None else 4.0,
        minutes_since_last_ping=gap_min,
        itinerary_distance_m=deviation_m,
        battery_pct=battery_pct if battery_pct is not None else 100.0,
    )
    assessment = get_model().assess(ctx)

    ping = LocationPing(
        tourist_id=tourist.id,
        lat=lat,
        lng=lng,
        accuracy_m=accuracy_m,
        speed_kmh=effective_speed,
        battery_pct=battery_pct,
        recorded_at=recorded_at.replace(tzinfo=None),
        risk_score=assessment.score,
        risk_level=assessment.level,
        risk_factors=assessment.as_dict(),
        zone_ids=[z.id for z in inside],
    )
    db.add(ping)

    alerts = _raise_alerts(
        db,
        tourist=tourist,
        lat=lat,
        lng=lng,
        assessment=assessment,
        entered=entered,
        exited=exited,
        previous=previous,
        recorded_at=recorded_at,
        trip=trip,
    )

    db.commit()
    db.refresh(ping)
    for alert in alerts:
        db.refresh(alert)

    nearest = lbs.nearby_services(db, lat, lng, limit=5)
    approaching = gf.nearby_hazard_zones(db, lat, lng)

    return {
        "ping": ping,
        "assessment": assessment,
        "zones": inside,
        "alerts": alerts,
        "nearest_services": nearest,
        "recommendations": build_recommendations(assessment, inside, nearest, approaching),
    }


def _raise_alerts(
    db: Session,
    *,
    tourist: User,
    lat: float,
    lng: float,
    assessment: RiskAssessment,
    entered: list[GeoFence],
    exited: list[GeoFence],
    previous: LocationPing | None,
    recorded_at: datetime,
    trip: Trip | None,
) -> list[Alert]:
    created: list[Alert] = []

    def add(alert_type: AlertType, severity: Severity, message: str, zone_id: int | None = None):
        alert = Alert(
            tourist_id=tourist.id,
            zone_id=zone_id,
            alert_type=alert_type,
            severity=severity,
            message=message,
            lat=lat,
            lng=lng,
            risk_score=assessment.score,
        )
        db.add(alert)
        created.append(alert)

    for zone in entered:
        if zone.category in (ZoneCategory.SAFE, ZoneCategory.TOURIST_SPOT):
            severity = Severity.INFO
            message = f"{tourist.full_name} entered {zone.name}."
        elif zone.category == ZoneCategory.RESTRICTED:
            severity = Severity.CRITICAL
            message = f"{tourist.full_name} entered RESTRICTED zone: {zone.name}."
        else:
            severity = Severity.WARNING
            message = (
                f"{tourist.full_name} entered {zone.category.value.replace('_', ' ')} "
                f"zone: {zone.name}."
            )
        add(AlertType.GEOFENCE_ENTRY, severity, message, zone.id)

    for zone in exited:
        if zone.category in (ZoneCategory.HIGH_RISK, ZoneCategory.RESTRICTED):
            add(
                AlertType.GEOFENCE_EXIT,
                Severity.INFO,
                f"{tourist.full_name} left {zone.name} and is no longer in that zone.",
                zone.id,
            )

    # Only alert on a risk *transition* so a tourist parked in a risky area does
    # not flood the console with duplicates every 10 seconds.
    previous_level = previous.risk_level if previous is not None else RiskLevel.SAFE
    if assessment.level in (RiskLevel.HIGH, RiskLevel.CRITICAL) and (
        previous is None or _level_rank(assessment.level) > _level_rank(previous_level)
    ):
        top = assessment.top_factors(2)
        drivers = ", ".join(f["label"].lower() for f in top) or "multiple factors"
        add(
            AlertType.HIGH_RISK,
            SEVERITY_FOR_LEVEL[assessment.level],
            (
                f"AI risk model rates {tourist.full_name} as {assessment.level.value.upper()} "
                f"({assessment.safety_score}/100 safety). Main drivers: {drivers}."
            ),
        )

    for finding in detect_anomalies(db, tourist, lat, lng, previous, recorded_at, trip):
        # Suppress repeats of the same anomaly within the last 15 minutes.
        if not _recent_alert_exists(db, tourist.id, finding["type"], minutes=15):
            add(finding["type"], finding["severity"], finding["message"])

    return created


def _level_rank(level: RiskLevel) -> int:
    return [RiskLevel.SAFE, RiskLevel.CAUTION, RiskLevel.HIGH, RiskLevel.CRITICAL].index(level)


def _recent_alert_exists(db: Session, tourist_id: int, alert_type: AlertType, minutes: int) -> bool:
    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).replace(tzinfo=None)
    return (
        db.scalars(
            select(Alert.id)
            .where(
                Alert.tourist_id == tourist_id,
                Alert.alert_type == alert_type,
                Alert.created_at >= cutoff,
            )
            .limit(1)
        ).first()
        is not None
    )
