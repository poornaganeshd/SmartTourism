"""SOS emergency lifecycle: raise, triage, dispatch, resolve."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from ..deps import AuthorityUser, CurrentUser, DbSession, TouristUser
from ..models import (
    Alert,
    AlertType,
    AuditEvent,
    IncidentStatus,
    SOSIncident,
    Severity,
    User,
    UserRole,
    utcnow,
)
from ..realtime import hub, publish
from ..schemas import SOSCreate, SOSOut, SOSUpdate
from ..services import lbs

router = APIRouter(prefix="/sos", tags=["emergency"])


def _load(db, incident_id: int) -> SOSIncident:
    incident = db.scalars(
        select(SOSIncident)
        .where(SOSIncident.id == incident_id)
        .options(selectinload(SOSIncident.tourist).selectinload(User.profile))
    ).first()
    if incident is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found.")
    return incident


@router.post("", response_model=SOSOut, status_code=status.HTTP_201_CREATED)
async def raise_sos(payload: SOSCreate, current_user: TouristUser, db: DbSession):
    """Panic button. Captures position and the nearest responders immediately."""
    open_incident = db.scalars(
        select(SOSIncident).where(
            SOSIncident.tourist_id == current_user.id,
            SOSIncident.status.notin_([IncidentStatus.RESOLVED, IncidentStatus.CANCELLED]),
        )
    ).first()
    if open_incident is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You already have an active SOS. Responders have been notified.",
        )

    incident = SOSIncident(
        tourist_id=current_user.id,
        lat=payload.lat,
        lng=payload.lng,
        message=payload.message,
        nearest_services=lbs.emergency_snapshot(db, payload.lat, payload.lng),
    )
    db.add(incident)
    db.add(
        Alert(
            tourist_id=current_user.id,
            alert_type=AlertType.SOS,
            severity=Severity.CRITICAL,
            message=f"SOS raised by {current_user.full_name}."
            + (f" Message: {payload.message}" if payload.message else ""),
            lat=payload.lat,
            lng=payload.lng,
            risk_score=1.0,
        )
    )
    db.commit()

    incident = _load(db, incident.id)
    out = SOSOut.model_validate(incident)
    publish(hub.broadcast_to_authorities("sos.new", out.model_dump()))
    publish(hub.send_to_user(current_user.id, "sos.acknowledged_receipt", out.model_dump()))
    return out


@router.get("", response_model=list[SOSOut])
def list_incidents(
    current_user: CurrentUser,
    db: DbSession,
    status_filter: IncidentStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=500),
):
    stmt = (
        select(SOSIncident)
        .options(selectinload(SOSIncident.tourist).selectinload(User.profile))
        .order_by(SOSIncident.created_at.desc())
        .limit(limit)
    )
    # Tourists only ever see their own incidents.
    if current_user.role != UserRole.AUTHORITY:
        stmt = stmt.where(SOSIncident.tourist_id == current_user.id)
    if status_filter is not None:
        stmt = stmt.where(SOSIncident.status == status_filter)
    return [SOSOut.model_validate(i) for i in db.scalars(stmt).all()]


@router.get("/active", response_model=list[SOSOut])
def active_incidents(current_user: AuthorityUser, db: DbSession):
    incidents = db.scalars(
        select(SOSIncident)
        .options(selectinload(SOSIncident.tourist).selectinload(User.profile))
        .where(
            SOSIncident.status.notin_([IncidentStatus.RESOLVED, IncidentStatus.CANCELLED])
        )
        .order_by(SOSIncident.created_at.desc())
    ).all()
    return [SOSOut.model_validate(i) for i in incidents]


@router.patch("/{incident_id}", response_model=SOSOut)
async def update_incident(
    incident_id: int, payload: SOSUpdate, current_user: AuthorityUser, db: DbSession
):
    incident = _load(db, incident_id)

    incident.status = payload.status
    incident.responder_id = current_user.id
    if payload.response_notes is not None:
        incident.response_notes = payload.response_notes
    if payload.status in (IncidentStatus.RESOLVED, IncidentStatus.CANCELLED):
        incident.resolved_at = utcnow()

    db.add(
        AuditEvent(
            actor_id=current_user.id,
            action=f"sos.{payload.status.value}",
            detail=f"Incident #{incident.id} set to {payload.status.value}",
            entity_type="sos_incident",
            entity_id=incident.id,
        )
    )
    db.commit()

    incident = _load(db, incident_id)
    out = SOSOut.model_validate(incident)
    publish(hub.broadcast_to_authorities("sos.updated", out.model_dump()))
    publish(hub.send_to_user(incident.tourist_id, "sos.updated", out.model_dump()))
    return out


@router.post("/{incident_id}/cancel", response_model=SOSOut)
async def cancel_own_sos(incident_id: int, current_user: TouristUser, db: DbSession):
    """A tourist standing down their own false alarm."""
    incident = _load(db, incident_id)
    if incident.tourist_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="This is not your incident."
        )
    if incident.status in (IncidentStatus.RESOLVED, IncidentStatus.CANCELLED):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="This incident is already closed."
        )

    incident.status = IncidentStatus.CANCELLED
    incident.resolved_at = utcnow()
    incident.response_notes = "Stood down by the tourist."
    db.commit()

    incident = _load(db, incident_id)
    out = SOSOut.model_validate(incident)
    publish(hub.broadcast_to_authorities("sos.updated", out.model_dump()))
    return out
