"""Location-Based Services: find the emergency facilities closest to a point."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import SafetyService, ServiceType
from .geo import haversine_m


def nearby_services(
    db: Session,
    lat: float,
    lng: float,
    limit: int = 10,
    max_distance_m: float | None = None,
    service_type: ServiceType | None = None,
) -> list[tuple[SafetyService, float]]:
    """Services ordered by great-circle distance from the point."""
    stmt = select(SafetyService)
    if service_type is not None:
        stmt = stmt.where(SafetyService.service_type == service_type)

    scored = [
        (svc, haversine_m(lat, lng, svc.lat, svc.lng)) for svc in db.scalars(stmt).all()
    ]
    if max_distance_m is not None:
        scored = [item for item in scored if item[1] <= max_distance_m]
    scored.sort(key=lambda item: item[1])
    return scored[:limit]


def nearest_distance_m(db: Session, lat: float, lng: float, default: float = 5000.0) -> float:
    """Distance to the single closest emergency service — the isolation signal."""
    closest = nearby_services(db, lat, lng, limit=1)
    return closest[0][1] if closest else default


def emergency_snapshot(db: Session, lat: float, lng: float, limit: int = 3) -> list[dict]:
    """Compact list of responders stored alongside an SOS incident."""
    return [
        {
            "id": svc.id,
            "name": svc.name,
            "type": svc.service_type.value,
            "phone": svc.phone,
            "address": svc.address,
            "lat": svc.lat,
            "lng": svc.lng,
            "distance_m": round(dist, 1),
        }
        for svc, dist in nearby_services(db, lat, lng, limit=limit)
    ]
