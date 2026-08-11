"""Geo-fence management. Reads are open to any signed-in user; writes are
restricted to authority accounts."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select

from ..deps import AuthorityUser, CurrentUser, DbSession
from ..models import AuditEvent, GeoFence, ZoneShape
from ..realtime import hub, publish
from ..schemas import GeoFenceCreate, GeoFenceOut, GeoFenceUpdate
from ..services import geofence as gf

router = APIRouter(prefix="/zones", tags=["geo-fencing"])


def _validate_shape(shape: ZoneShape, data: GeoFenceCreate | GeoFenceUpdate, zone: GeoFence | None = None):
    if shape == ZoneShape.CIRCLE:
        lat = data.center_lat if data.center_lat is not None else (zone.center_lat if zone else None)
        lng = data.center_lng if data.center_lng is not None else (zone.center_lng if zone else None)
        radius = data.radius_m if data.radius_m is not None else (zone.radius_m if zone else None)
        if lat is None or lng is None or not radius:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="A circular zone needs center_lat, center_lng and radius_m.",
            )
    else:
        polygon = data.polygon if data.polygon is not None else (zone.polygon if zone else None)
        if not polygon or len(polygon) < 3:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="A polygon zone needs at least 3 vertices.",
            )


@router.get("", response_model=list[GeoFenceOut])
def list_zones(
    current_user: CurrentUser,
    db: DbSession,
    active_only: bool = Query(default=True),
):
    stmt = select(GeoFence).order_by(GeoFence.risk_weight.desc(), GeoFence.id)
    if active_only:
        stmt = stmt.where(GeoFence.is_active.is_(True))
    return [GeoFenceOut.model_validate(z) for z in db.scalars(stmt).all()]


@router.get("/at", response_model=list[GeoFenceOut])
def zones_at_point(
    current_user: CurrentUser,
    db: DbSession,
    lat: float = Query(ge=-90, le=90),
    lng: float = Query(ge=-180, le=180),
):
    """Which fences enclose this point — used by the map preview tool."""
    return [GeoFenceOut.model_validate(z) for z in gf.zones_containing(db, lat, lng)]


@router.post("", response_model=GeoFenceOut, status_code=status.HTTP_201_CREATED)
async def create_zone(payload: GeoFenceCreate, current_user: AuthorityUser, db: DbSession):
    _validate_shape(payload.shape, payload)

    data = payload.model_dump()
    # An explicit risk_weight wins; otherwise derive it from the category.
    if "risk_weight" not in payload.model_fields_set:
        data["risk_weight"] = gf.CATEGORY_RISK[payload.category]

    zone = GeoFence(**data, created_by=current_user.id)
    db.add(zone)
    db.add(
        AuditEvent(
            actor_id=current_user.id,
            action="zone.create",
            detail=f"Created zone '{zone.name}' ({zone.category.value})",
            entity_type="geofence",
        )
    )
    db.commit()
    db.refresh(zone)

    out = GeoFenceOut.model_validate(zone)
    publish(hub.broadcast_all("zone.created", out.model_dump()))
    return out


@router.patch("/{zone_id}", response_model=GeoFenceOut)
async def update_zone(
    zone_id: int, payload: GeoFenceUpdate, current_user: AuthorityUser, db: DbSession
):
    zone = db.get(GeoFence, zone_id)
    if zone is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Zone not found.")

    _validate_shape(zone.shape, payload, zone)

    updates = payload.model_dump(exclude_unset=True)
    # Keep the risk weight in step with a category change unless it was set too.
    if "category" in updates and "risk_weight" not in updates:
        updates["risk_weight"] = gf.CATEGORY_RISK[updates["category"]]

    for field, value in updates.items():
        setattr(zone, field, value)

    db.add(
        AuditEvent(
            actor_id=current_user.id,
            action="zone.update",
            detail=f"Updated zone '{zone.name}'",
            entity_type="geofence",
            entity_id=zone.id,
        )
    )
    db.commit()
    db.refresh(zone)

    out = GeoFenceOut.model_validate(zone)
    publish(hub.broadcast_all("zone.updated", out.model_dump()))
    return out


@router.delete("/{zone_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_zone(zone_id: int, current_user: AuthorityUser, db: DbSession):
    zone = db.get(GeoFence, zone_id)
    if zone is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Zone not found.")

    name = zone.name
    db.delete(zone)
    db.add(
        AuditEvent(
            actor_id=current_user.id,
            action="zone.delete",
            detail=f"Deleted zone '{name}'",
            entity_type="geofence",
        )
    )
    db.commit()
    publish(hub.broadcast_all("zone.deleted", {"id": zone_id}))
