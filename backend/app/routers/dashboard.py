"""Authority monitoring console: live tourist roster, statistics and model info."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from ..config import settings
from ..deps import AuthorityUser, DbSession
from ..models import (
    Alert,
    GeoFence,
    IncidentStatus,
    LocationPing,
    RiskLevel,
    SOSIncident,
    TouristProfile,
    User,
    UserRole,
)
from ..schemas import (
    DashboardStats,
    ModelInfo,
    MonitoredTourist,
    PingOut,
    TouristBrief,
)
from ..services import geofence as gf
from ..services import lbs
from ..services.risk_engine import (
    FEATURE_LABELS,
    RiskContext,
    get_model,
    train_and_save,
)
from ..schemas import RiskSimulationRequest

router = APIRouter(prefix="/dashboard", tags=["authority dashboard"])


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _latest_ping_subquery():
    """Row id of the most recent ping for each tourist."""
    return (
        select(func.max(LocationPing.id).label("ping_id"))
        .group_by(LocationPing.tourist_id)
        .subquery()
    )


@router.get("/tourists", response_model=list[MonitoredTourist])
def monitored_tourists(current_user: AuthorityUser, db: DbSession):
    """Every registered tourist with their latest known position and risk."""
    tourists = list(
        db.scalars(
            select(User)
            .where(User.role == UserRole.TOURIST, User.is_active.is_(True))
            .options(selectinload(User.profile))
            .order_by(User.full_name)
        ).all()
    )

    latest_ids = _latest_ping_subquery()
    pings = {
        p.tourist_id: p
        for p in db.scalars(
            select(LocationPing).join(latest_ids, LocationPing.id == latest_ids.c.ping_id)
        ).all()
    }

    open_sos_ids = set(
        db.scalars(
            select(SOSIncident.tourist_id).where(
                SOSIncident.status.notin_([IncidentStatus.RESOLVED, IncidentStatus.CANCELLED])
            )
        ).all()
    )

    zone_names = {z.id: z.name for z in db.scalars(select(GeoFence)).all()}
    now = datetime.now(timezone.utc)
    stale_after = timedelta(minutes=settings.inactivity_threshold_minutes)

    rows: list[MonitoredTourist] = []
    for tourist in tourists:
        ping = pings.get(tourist.id)
        last_seen = _aware(ping.recorded_at) if ping else None
        rows.append(
            MonitoredTourist(
                id=tourist.id,
                full_name=tourist.full_name,
                email=tourist.email,
                phone=tourist.phone,
                digital_id=tourist.profile.digital_id if tourist.profile else None,
                nationality=tourist.profile.nationality if tourist.profile else None,
                lat=ping.lat if ping else None,
                lng=ping.lng if ping else None,
                risk_score=ping.risk_score if ping else 0.0,
                risk_level=ping.risk_level if ping else RiskLevel.SAFE,
                safety_score=int(round((1 - ping.risk_score) * 100)) if ping else 100,
                last_seen=last_seen,
                is_stale=(last_seen is None) or (now - last_seen > stale_after),
                battery_pct=ping.battery_pct if ping else None,
                active_zones=[zone_names.get(zid, "Unknown") for zid in (ping.zone_ids or [])]
                if ping
                else [],
                open_sos=tourist.id in open_sos_ids,
            )
        )

    # Most urgent first: live SOS, then risk score, then staleness.
    rows.sort(key=lambda r: (not r.open_sos, -r.risk_score, not r.is_stale))
    return rows


@router.get("/stats", response_model=DashboardStats)
def stats(current_user: AuthorityUser, db: DbSession):
    now = datetime.now(timezone.utc)
    stale_cutoff = (now - timedelta(minutes=settings.inactivity_threshold_minutes)).replace(
        tzinfo=None
    )
    day_cutoff = (now - timedelta(hours=24)).replace(tzinfo=None)

    total_tourists = (
        db.scalar(select(func.count(User.id)).where(User.role == UserRole.TOURIST)) or 0
    )

    latest_ids = _latest_ping_subquery()
    latest = list(
        db.scalars(
            select(LocationPing).join(latest_ids, LocationPing.id == latest_ids.c.ping_id)
        ).all()
    )

    active = [p for p in latest if p.recorded_at and p.recorded_at >= stale_cutoff]
    distribution = {level.value: 0 for level in RiskLevel}
    for ping in latest:
        distribution[ping.risk_level.value] += 1

    high_risk = sum(
        1 for p in active if p.risk_level in (RiskLevel.HIGH, RiskLevel.CRITICAL)
    )
    avg_safety = (
        round(sum((1 - p.risk_score) * 100 for p in latest) / len(latest), 1) if latest else 100.0
    )

    alerts_24h = list(db.scalars(select(Alert).where(Alert.created_at >= day_cutoff)).all())
    by_type: dict[str, int] = {}
    for alert in alerts_24h:
        by_type[alert.alert_type.value] = by_type.get(alert.alert_type.value, 0) + 1

    return DashboardStats(
        total_tourists=total_tourists,
        active_tourists=len(active),
        stale_tourists=len(latest) - len(active),
        open_incidents=db.scalar(
            select(func.count(SOSIncident.id)).where(
                SOSIncident.status.notin_([IncidentStatus.RESOLVED, IncidentStatus.CANCELLED])
            )
        )
        or 0,
        unacknowledged_alerts=db.scalar(
            select(func.count(Alert.id)).where(Alert.acknowledged.is_(False))
        )
        or 0,
        zones_total=db.scalar(
            select(func.count(GeoFence.id)).where(GeoFence.is_active.is_(True))
        )
        or 0,
        high_risk_tourists=high_risk,
        avg_safety_score=avg_safety,
        risk_distribution=distribution,
        alerts_last_24h=len(alerts_24h),
        alerts_by_type=by_type,
    )


@router.get("/tourists/{tourist_id}", response_model=dict)
def tourist_detail(tourist_id: int, current_user: AuthorityUser, db: DbSession):
    """Full dossier a responder needs when acting on an alert."""
    tourist = db.scalars(
        select(User)
        .where(User.id == tourist_id, User.role == UserRole.TOURIST)
        .options(selectinload(User.profile))
    ).first()
    if tourist is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tourist not found.")

    track = list(
        db.scalars(
            select(LocationPing)
            .where(LocationPing.tourist_id == tourist_id)
            .order_by(LocationPing.recorded_at.desc())
            .limit(200)
        ).all()
    )
    recent_alerts = list(
        db.scalars(
            select(Alert)
            .where(Alert.tourist_id == tourist_id)
            .order_by(Alert.created_at.desc())
            .limit(20)
        ).all()
    )

    latest = track[0] if track else None
    nearby = (
        lbs.emergency_snapshot(db, latest.lat, latest.lng, limit=5) if latest is not None else []
    )

    return {
        "tourist": TouristBrief.model_validate(tourist).model_dump(),
        "latest": PingOut.model_validate(latest).model_dump() if latest else None,
        "track": [PingOut.model_validate(p).model_dump() for p in reversed(track)],
        "alerts": [
            {
                "id": a.id,
                "alert_type": a.alert_type.value,
                "severity": a.severity.value,
                "message": a.message,
                "created_at": a.created_at.isoformat(),
                "acknowledged": a.acknowledged,
            }
            for a in recent_alerts
        ],
        "nearest_services": nearby,
        "current_zones": [
            {"id": z.id, "name": z.name, "category": z.category.value}
            for z in (gf.zones_containing(db, latest.lat, latest.lng) if latest else [])
        ],
    }


@router.get("/model", response_model=ModelInfo)
def model_info(current_user: AuthorityUser):
    """Transparency endpoint: the live weights of the risk classifier."""
    model = get_model()
    return ModelInfo(**{k: v for k, v in model.to_dict().items() if k != "auc"})


@router.post("/model/retrain", response_model=ModelInfo)
def retrain_model(current_user: AuthorityUser):
    model = train_and_save()
    return ModelInfo(**{k: v for k, v in model.to_dict().items() if k != "auc"})


@router.get("/model/features", response_model=dict)
def model_features(current_user: AuthorityUser):
    model = get_model()
    return {
        "features": [
            {"name": name, "label": label, "weight": model.weights.get(name, 0.0)}
            for name, label in FEATURE_LABELS.items()
        ],
        "bias": model.bias,
        "accuracy": model.accuracy,
        "auc": model.auc,
        "training_samples": model.training_samples,
        "thresholds": {"caution": 0.28, "high": 0.50, "critical": 0.75},
    }


@router.post("/model/simulate", response_model=dict)
def simulate_risk(payload: RiskSimulationRequest, current_user: AuthorityUser, db: DbSession):
    """Score a hypothetical position — the dashboard's 'what-if' planning tool."""
    zones = gf.zones_containing(db, payload.lat, payload.lng)
    ctx = RiskContext(
        zone_risk=gf.zone_risk_for(zones),
        hour_local=payload.hour if payload.hour is not None else datetime.now().hour,
        nearest_service_m=lbs.nearest_distance_m(db, payload.lat, payload.lng),
        speed_kmh=payload.speed_kmh,
        minutes_since_last_ping=payload.minutes_since_last_ping,
        battery_pct=payload.battery_pct,
    )
    assessment = get_model().assess(ctx)
    return {
        **assessment.as_dict(),
        "zones": [{"id": z.id, "name": z.name, "category": z.category.value} for z in zones],
    }


@router.get("/heatmap", response_model=list[dict])
def risk_heatmap(
    current_user: AuthorityUser,
    db: DbSession,
    hours: int = Query(default=24, ge=1, le=720),
):
    """Aggregated risk per ~1 km grid cell, for the dashboard heat layer."""
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).replace(tzinfo=None)
    pings = db.scalars(
        select(LocationPing).where(LocationPing.recorded_at >= cutoff)
    ).all()

    buckets: dict[tuple[float, float], list[float]] = {}
    for ping in pings:
        key = (round(ping.lat, 2), round(ping.lng, 2))
        buckets.setdefault(key, []).append(ping.risk_score)

    return [
        {
            "lat": lat,
            "lng": lng,
            "count": len(scores),
            "avg_risk": round(sum(scores) / len(scores), 3),
            "max_risk": round(max(scores), 3),
        }
        for (lat, lng), scores in sorted(
            buckets.items(), key=lambda kv: -sum(kv[1]) / len(kv[1])
        )
    ]
