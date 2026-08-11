"""GPS ingest and location history."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select

from ..deps import CurrentUser, DbSession, TouristUser
from ..models import LocationPing, User, UserRole
from ..realtime import hub, publish
from ..schemas import (
    AlertOut,
    GeoFenceOut,
    LocationIn,
    PingOut,
    TrackingResult,
)
from ..services import monitoring

router = APIRouter(prefix="/tracking", tags=["tracking"])


@router.post("/ping", response_model=TrackingResult, status_code=status.HTTP_201_CREATED)
async def submit_location(payload: LocationIn, current_user: TouristUser, db: DbSession):
    """Record a GPS sample, score it, and fan the result out to authorities."""
    if current_user.profile is not None and not current_user.profile.tracking_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Location tracking is switched off for this account.",
        )

    result = monitoring.process_ping(
        db,
        current_user,
        payload.lat,
        payload.lng,
        accuracy_m=payload.accuracy_m,
        speed_kmh=payload.speed_kmh,
        battery_pct=payload.battery_pct,
        recorded_at=payload.recorded_at,
    )

    assessment = result["assessment"]
    ping_out = PingOut.model_validate(result["ping"])
    alerts_out = [AlertOut.model_validate(a) for a in result["alerts"]]
    zones_out = [GeoFenceOut.model_validate(z) for z in result["zones"]]

    publish(
        hub.broadcast_to_authorities(
            "tourist.location",
            {
                "tourist": {
                    "id": current_user.id,
                    "full_name": current_user.full_name,
                    "email": current_user.email,
                    "phone": current_user.phone,
                },
                "ping": ping_out.model_dump(),
                "zones": [z.model_dump() for z in zones_out],
                "safety_score": assessment.safety_score,
            },
        )
    )

    for alert in alerts_out:
        publish(hub.broadcast_to_authorities("alert.new", alert.model_dump()))
        publish(hub.send_to_user(current_user.id, "alert.new", alert.model_dump()))

    return TrackingResult(
        ping=ping_out,
        risk_score=assessment.score,
        risk_level=assessment.level,
        safety_score=assessment.safety_score,
        factors=assessment.as_dict(),
        zones=zones_out,
        alerts=alerts_out,
        recommendations=result["recommendations"],
    )


@router.get("/history", response_model=list[PingOut])
def my_history(
    current_user: TouristUser,
    db: DbSession,
    limit: int = Query(default=100, ge=1, le=1000),
    hours: int = Query(default=24, ge=1, le=720),
):
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).replace(tzinfo=None)
    pings = db.scalars(
        select(LocationPing)
        .where(LocationPing.tourist_id == current_user.id, LocationPing.recorded_at >= cutoff)
        .order_by(LocationPing.recorded_at.desc())
        .limit(limit)
    ).all()
    return [PingOut.model_validate(p) for p in reversed(list(pings))]


@router.get("/history/{tourist_id}", response_model=list[PingOut])
def tourist_history(
    tourist_id: int,
    current_user: CurrentUser,
    db: DbSession,
    limit: int = Query(default=200, ge=1, le=1000),
    hours: int = Query(default=24, ge=1, le=720),
):
    """A tourist's track. Tourists may only read their own."""
    if current_user.role != UserRole.AUTHORITY and current_user.id != tourist_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You may only view your own location history.",
        )
    if db.get(User, tourist_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tourist not found.")

    cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).replace(tzinfo=None)
    pings = db.scalars(
        select(LocationPing)
        .where(LocationPing.tourist_id == tourist_id, LocationPing.recorded_at >= cutoff)
        .order_by(LocationPing.recorded_at.desc())
        .limit(limit)
    ).all()
    return [PingOut.model_validate(p) for p in reversed(list(pings))]


@router.get("/latest", response_model=PingOut | None)
def my_latest(current_user: TouristUser, db: DbSession):
    ping = monitoring.last_ping(db, current_user.id)
    return PingOut.model_validate(ping) if ping else None
