"""Geometry and geo-fence containment."""
from __future__ import annotations

import pytest

from app.models import GeoFence, ZoneCategory, ZoneShape
from app.services.geo import haversine_m, offset_point, point_in_circle, point_in_polygon
from app.services.geofence import contains, distance_to_zone_m, zone_risk_for

CHENNAI = (13.0827, 80.2707)


def test_haversine_zero_distance():
    assert haversine_m(*CHENNAI, *CHENNAI) == pytest.approx(0.0, abs=1e-6)


def test_haversine_known_distance():
    # Chennai -> Bengaluru is roughly 290 km great-circle.
    distance = haversine_m(13.0827, 80.2707, 12.9716, 77.5946)
    assert 280_000 < distance < 300_000


def test_haversine_is_symmetric():
    a = haversine_m(13.0, 80.0, 13.1, 80.1)
    b = haversine_m(13.1, 80.1, 13.0, 80.0)
    assert a == pytest.approx(b)


def test_offset_point_lands_at_requested_distance():
    lat, lng = offset_point(*CHENNAI, 1000, 90)
    assert haversine_m(*CHENNAI, lat, lng) == pytest.approx(1000, rel=0.01)


def test_point_in_circle():
    assert point_in_circle(13.0827, 80.2707, 13.0827, 80.2707, 100)
    assert not point_in_circle(13.2, 80.4, 13.0827, 80.2707, 1000)


def test_point_in_polygon_square():
    square = [[0.0, 0.0], [0.0, 2.0], [2.0, 2.0], [2.0, 0.0]]
    assert point_in_polygon(1.0, 1.0, square)
    assert not point_in_polygon(3.0, 1.0, square)
    assert not point_in_polygon(1.0, 3.0, square)


def test_point_in_polygon_concave_notch():
    # An L-shape: the notch at (1.5, 1.5) must read as outside.
    l_shape = [[0, 0], [0, 2], [1, 2], [1, 1], [2, 1], [2, 0]]
    assert point_in_polygon(0.5, 0.5, l_shape)
    assert not point_in_polygon(1.5, 1.5, l_shape)


def test_point_in_polygon_rejects_degenerate():
    assert not point_in_polygon(1.0, 1.0, [[0, 0], [1, 1]])
    assert not point_in_polygon(1.0, 1.0, [])


def test_contains_circle_zone():
    zone = GeoFence(
        name="Circle",
        category=ZoneCategory.CAUTION,
        shape=ZoneShape.CIRCLE,
        center_lat=13.0,
        center_lng=80.0,
        radius_m=500,
        risk_weight=0.4,
    )
    assert contains(zone, 13.0, 80.0)
    assert not contains(zone, 13.05, 80.05)


def test_contains_polygon_zone():
    zone = GeoFence(
        name="Poly",
        category=ZoneCategory.RESTRICTED,
        shape=ZoneShape.POLYGON,
        polygon=[[13.0, 80.0], [13.0, 80.1], [13.1, 80.1], [13.1, 80.0]],
        risk_weight=0.95,
    )
    assert contains(zone, 13.05, 80.05)
    assert not contains(zone, 12.9, 80.05)


def test_distance_to_zone_is_zero_when_inside():
    zone = GeoFence(
        name="Circle",
        category=ZoneCategory.CAUTION,
        shape=ZoneShape.CIRCLE,
        center_lat=13.0,
        center_lng=80.0,
        radius_m=500,
        risk_weight=0.4,
    )
    assert distance_to_zone_m(zone, 13.0, 80.0) == 0.0
    # 2 km north of a 500 m circle leaves roughly 1.5 km to the boundary.
    outside = distance_to_zone_m(zone, *offset_point(13.0, 80.0, 2000, 0))
    assert outside == pytest.approx(1500, rel=0.05)


def test_overlapping_zones_resolve_to_highest_risk():
    zones = [
        GeoFence(name="a", risk_weight=0.1, category=ZoneCategory.SAFE),
        GeoFence(name="b", risk_weight=0.75, category=ZoneCategory.HIGH_RISK),
        GeoFence(name="c", risk_weight=0.45, category=ZoneCategory.CAUTION),
    ]
    assert zone_risk_for(zones) == 0.75
    assert zone_risk_for([]) == 0.0
