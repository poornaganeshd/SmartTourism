"""Location-Based Services directory (hospitals, police, help desks)."""
from __future__ import annotations

from fastapi import APIRouter, Query, status

from ..deps import AuthorityUser, CurrentUser, DbSession
from ..models import SafetyService, ServiceType
from ..schemas import NearbyService, SafetyServiceCreate, SafetyServiceOut
from ..services import lbs

router = APIRouter(prefix="/services", tags=["location-based services"])


@router.get("", response_model=list[SafetyServiceOut])
def list_services(current_user: CurrentUser, db: DbSession):
    from sqlalchemy import select

    return [
        SafetyServiceOut.model_validate(s)
        for s in db.scalars(select(SafetyService).order_by(SafetyService.name)).all()
    ]


@router.get("/nearby", response_model=list[NearbyService])
def find_nearby(
    current_user: CurrentUser,
    db: DbSession,
    lat: float = Query(ge=-90, le=90),
    lng: float = Query(ge=-180, le=180),
    limit: int = Query(default=10, ge=1, le=50),
    max_distance_km: float | None = Query(default=None, gt=0),
    service_type: ServiceType | None = Query(default=None),
):
    """Emergency facilities closest to a point, nearest first."""
    results = lbs.nearby_services(
        db,
        lat,
        lng,
        limit=limit,
        max_distance_m=max_distance_km * 1000 if max_distance_km else None,
        service_type=service_type,
    )
    return [
        NearbyService(
            **SafetyServiceOut.model_validate(svc).model_dump(), distance_m=round(dist, 1)
        )
        for svc, dist in results
    ]


@router.post("", response_model=SafetyServiceOut, status_code=status.HTTP_201_CREATED)
def create_service(payload: SafetyServiceCreate, current_user: AuthorityUser, db: DbSession):
    service = SafetyService(**payload.model_dump())
    db.add(service)
    db.commit()
    db.refresh(service)
    return SafetyServiceOut.model_validate(service)
