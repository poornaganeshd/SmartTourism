"""Alert feed and acknowledgement."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select

from ..deps import AuthorityUser, CurrentUser, DbSession
from ..models import Alert, AlertType, Severity, UserRole, utcnow
from ..realtime import hub, publish
from ..schemas import AlertOut

router = APIRouter(prefix="/alerts", tags=["alerts"])


@router.get("", response_model=list[AlertOut])
def list_alerts(
    current_user: CurrentUser,
    db: DbSession,
    limit: int = Query(default=100, ge=1, le=500),
    hours: int = Query(default=48, ge=1, le=720),
    severity: Severity | None = Query(default=None),
    alert_type: AlertType | None = Query(default=None),
    unacknowledged_only: bool = Query(default=False),
    tourist_id: int | None = Query(default=None),
):
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).replace(tzinfo=None)
    stmt = (
        select(Alert)
        .where(Alert.created_at >= cutoff)
        .order_by(Alert.created_at.desc())
        .limit(limit)
    )

    # Tourists are scoped to their own alerts regardless of the filters given.
    if current_user.role != UserRole.AUTHORITY:
        stmt = stmt.where(Alert.tourist_id == current_user.id)
    elif tourist_id is not None:
        stmt = stmt.where(Alert.tourist_id == tourist_id)

    if severity is not None:
        stmt = stmt.where(Alert.severity == severity)
    if alert_type is not None:
        stmt = stmt.where(Alert.alert_type == alert_type)
    if unacknowledged_only:
        stmt = stmt.where(Alert.acknowledged.is_(False))

    return [AlertOut.model_validate(a) for a in db.scalars(stmt).all()]


@router.post("/{alert_id}/acknowledge", response_model=AlertOut)
async def acknowledge(alert_id: int, current_user: AuthorityUser, db: DbSession):
    alert = db.get(Alert, alert_id)
    if alert is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found.")

    alert.acknowledged = True
    alert.acknowledged_by = current_user.id
    alert.acknowledged_at = utcnow()
    db.commit()
    db.refresh(alert)

    out = AlertOut.model_validate(alert)
    publish(hub.broadcast_to_authorities("alert.acknowledged", out.model_dump()))
    return out


@router.post("/acknowledge-all", response_model=dict)
async def acknowledge_all(current_user: AuthorityUser, db: DbSession):
    pending = list(db.scalars(select(Alert).where(Alert.acknowledged.is_(False))).all())
    for alert in pending:
        alert.acknowledged = True
        alert.acknowledged_by = current_user.id
        alert.acknowledged_at = utcnow()
    db.commit()

    publish(hub.broadcast_to_authorities("alert.bulk_acknowledged", {"count": len(pending)}))
    return {"acknowledged": len(pending)}
