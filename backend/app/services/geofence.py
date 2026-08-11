"""Geo-fence evaluation: which virtual boundaries contain a given point."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import GeoFence, ZoneCategory, ZoneShape
from .geo import haversine_m, point_in_circle, point_in_polygon, polygon_centroid

# Default risk weight applied when a zone is created without an explicit value.
CATEGORY_RISK: dict[ZoneCategory, float] = {
    ZoneCategory.SAFE: 0.02,
    ZoneCategory.TOURIST_SPOT: 0.08,
    ZoneCategory.CAUTION: 0.45,
    ZoneCategory.HIGH_RISK: 0.75,
    ZoneCategory.RESTRICTED: 0.95,
}


def contains(zone: GeoFence, lat: float, lng: float) -> bool:
    if zone.shape == ZoneShape.POLYGON:
        return point_in_polygon(lat, lng, zone.polygon or [])
    if zone.center_lat is None or zone.center_lng is None or not zone.radius_m:
        return False
    return point_in_circle(lat, lng, zone.center_lat, zone.center_lng, zone.radius_m)


def active_zones(db: Session) -> list[GeoFence]:
    return list(db.scalars(select(GeoFence).where(GeoFence.is_active.is_(True))).all())


def zones_containing(db: Session, lat: float, lng: float) -> list[GeoFence]:
    """Every active fence whose boundary encloses the point."""
    return [z for z in active_zones(db) if contains(z, lat, lng)]


def zone_risk_for(zones: list[GeoFence]) -> float:
    """Overlapping fences resolve to the most severe risk weight."""
    return max((z.risk_weight for z in zones), default=0.0)


def zone_center(zone: GeoFence) -> tuple[float, float] | None:
    if zone.shape == ZoneShape.POLYGON and zone.polygon:
        return polygon_centroid(zone.polygon)
    if zone.center_lat is not None and zone.center_lng is not None:
        return zone.center_lat, zone.center_lng
    return None


def distance_to_zone_m(zone: GeoFence, lat: float, lng: float) -> float | None:
    """Approximate distance to the fence centre (0 when already inside)."""
    if contains(zone, lat, lng):
        return 0.0
    center = zone_center(zone)
    if center is None:
        return None
    dist = haversine_m(lat, lng, center[0], center[1])
    if zone.shape == ZoneShape.CIRCLE and zone.radius_m:
        return max(0.0, dist - zone.radius_m)
    return dist


def nearby_hazard_zones(
    db: Session, lat: float, lng: float, radius_m: float = 2000.0
) -> list[tuple[GeoFence, float]]:
    """Risky fences the tourist is approaching but has not yet entered."""
    results = []
    for zone in active_zones(db):
        if zone.category in (ZoneCategory.SAFE, ZoneCategory.TOURIST_SPOT):
            continue
        if contains(zone, lat, lng):
            continue
        dist = distance_to_zone_m(zone, lat, lng)
        if dist is not None and dist <= radius_m:
            results.append((zone, dist))
    return sorted(results, key=lambda item: item[1])
