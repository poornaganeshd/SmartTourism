"""SQLAlchemy ORM models for the Smart Tourist Safety Monitoring System."""
from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UserRole(str, enum.Enum):
    TOURIST = "tourist"
    AUTHORITY = "authority"


class ZoneCategory(str, enum.Enum):
    SAFE = "safe"
    TOURIST_SPOT = "tourist_spot"
    CAUTION = "caution"
    HIGH_RISK = "high_risk"
    RESTRICTED = "restricted"


class ZoneShape(str, enum.Enum):
    CIRCLE = "circle"
    POLYGON = "polygon"


class AlertType(str, enum.Enum):
    GEOFENCE_ENTRY = "geofence_entry"
    GEOFENCE_EXIT = "geofence_exit"
    HIGH_RISK = "high_risk"
    ANOMALY = "anomaly"
    INACTIVITY = "inactivity"
    ROUTE_DEVIATION = "route_deviation"
    SOS = "sos"


class Severity(str, enum.Enum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class RiskLevel(str, enum.Enum):
    SAFE = "safe"
    CAUTION = "caution"
    HIGH = "high"
    CRITICAL = "critical"


class IncidentStatus(str, enum.Enum):
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    DISPATCHED = "dispatched"
    RESOLVED = "resolved"
    CANCELLED = "cancelled"


class ServiceType(str, enum.Enum):
    HOSPITAL = "hospital"
    POLICE = "police"
    FIRE = "fire"
    TOURIST_HELPDESK = "tourist_helpdesk"
    EMBASSY = "embassy"
    SHELTER = "shelter"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(32))
    role: Mapped[UserRole] = mapped_column(Enum(UserRole), default=UserRole.TOURIST, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    profile: Mapped[TouristProfile | None] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    pings: Mapped[list[LocationPing]] = relationship(
        back_populates="tourist", cascade="all, delete-orphan"
    )
    alerts: Mapped[list[Alert]] = relationship(
        back_populates="tourist",
        cascade="all, delete-orphan",
        foreign_keys="Alert.tourist_id",
    )
    trips: Mapped[list[Trip]] = relationship(
        back_populates="tourist", cascade="all, delete-orphan"
    )


class TouristProfile(Base):
    """Digital tourist ID plus the emergency information responders need."""

    __tablename__ = "tourist_profiles"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    digital_id: Mapped[str] = mapped_column(
        String(36), default=lambda: str(uuid.uuid4()), unique=True, index=True
    )
    nationality: Mapped[str | None] = mapped_column(String(64))
    document_no: Mapped[str | None] = mapped_column(String(64))
    emergency_contact_name: Mapped[str | None] = mapped_column(String(120))
    emergency_contact_phone: Mapped[str | None] = mapped_column(String(32))
    blood_group: Mapped[str | None] = mapped_column(String(8))
    medical_notes: Mapped[str | None] = mapped_column(Text)
    tracking_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    user: Mapped[User] = relationship(back_populates="profile")


class Trip(Base):
    """A planned visit. Its itinerary anchors the route-deviation check."""

    __tablename__ = "trips"

    id: Mapped[int] = mapped_column(primary_key=True)
    tourist_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    destination: Mapped[str] = mapped_column(String(160), nullable=False)
    start_date: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    end_date: Mapped[datetime | None] = mapped_column(DateTime)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # [{"name": "Marina Beach", "lat": 13.05, "lng": 80.28, "day": 1}, ...]
    itinerary: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)

    tourist: Mapped[User] = relationship(back_populates="trips")


class GeoFence(Base):
    """A virtual boundary — circular or polygonal — with an attached risk weight."""

    __tablename__ = "geofences"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    category: Mapped[ZoneCategory] = mapped_column(
        Enum(ZoneCategory), default=ZoneCategory.CAUTION, nullable=False
    )
    shape: Mapped[ZoneShape] = mapped_column(
        Enum(ZoneShape), default=ZoneShape.CIRCLE, nullable=False
    )
    risk_weight: Mapped[float] = mapped_column(Float, default=0.5, nullable=False)
    center_lat: Mapped[float | None] = mapped_column(Float)
    center_lng: Mapped[float | None] = mapped_column(Float)
    radius_m: Mapped[float | None] = mapped_column(Float)
    # [[lat, lng], [lat, lng], ...] for polygon fences
    polygon: Mapped[list | None] = mapped_column(JSON)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class LocationPing(Base):
    """One GPS sample plus the risk assessment computed for it."""

    __tablename__ = "location_pings"

    id: Mapped[int] = mapped_column(primary_key=True)
    tourist_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    accuracy_m: Mapped[float | None] = mapped_column(Float)
    speed_kmh: Mapped[float | None] = mapped_column(Float)
    battery_pct: Mapped[float | None] = mapped_column(Float)
    recorded_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False, index=True)

    risk_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    risk_level: Mapped[RiskLevel] = mapped_column(
        Enum(RiskLevel), default=RiskLevel.SAFE, nullable=False
    )
    # Feature vector + contributing factors, kept for explainability.
    risk_factors: Mapped[dict] = mapped_column(JSON, default=dict)
    zone_ids: Mapped[list] = mapped_column(JSON, default=list)

    tourist: Mapped[User] = relationship(back_populates="pings")


class Alert(Base):
    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(primary_key=True)
    tourist_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    zone_id: Mapped[int | None] = mapped_column(ForeignKey("geofences.id", ondelete="SET NULL"))
    alert_type: Mapped[AlertType] = mapped_column(Enum(AlertType), nullable=False)
    severity: Mapped[Severity] = mapped_column(Enum(Severity), default=Severity.INFO, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    lat: Mapped[float | None] = mapped_column(Float)
    lng: Mapped[float | None] = mapped_column(Float)
    risk_score: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False, index=True)
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    acknowledged_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime)

    tourist: Mapped[User] = relationship(back_populates="alerts", foreign_keys=[tourist_id])
    zone: Mapped[GeoFence | None] = relationship()


class SOSIncident(Base):
    __tablename__ = "sos_incidents"

    id: Mapped[int] = mapped_column(primary_key=True)
    tourist_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    message: Mapped[str | None] = mapped_column(Text)
    status: Mapped[IncidentStatus] = mapped_column(
        Enum(IncidentStatus), default=IncidentStatus.OPEN, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False, index=True)
    responder_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    response_notes: Mapped[str | None] = mapped_column(Text)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Snapshot of the nearest emergency services at the moment of the SOS.
    nearest_services: Mapped[list] = mapped_column(JSON, default=list)

    tourist: Mapped[User] = relationship(foreign_keys=[tourist_id])
    responder: Mapped[User | None] = relationship(foreign_keys=[responder_id])


class SafetyService(Base):
    """Location-Based Services directory: hospitals, police stations, help desks."""

    __tablename__ = "safety_services"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    service_type: Mapped[ServiceType] = mapped_column(Enum(ServiceType), nullable=False)
    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    phone: Mapped[str | None] = mapped_column(String(32))
    address: Mapped[str | None] = mapped_column(String(255))
    open_24x7: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class ZoneOccupancy(Base):
    """Tracks which fences a tourist is currently inside, so entry/exit fires once."""

    __tablename__ = "zone_occupancy"

    id: Mapped[int] = mapped_column(primary_key=True)
    tourist_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    zone_id: Mapped[int] = mapped_column(ForeignKey("geofences.id", ondelete="CASCADE"), index=True)
    entered_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    exited_at: Mapped[datetime | None] = mapped_column(DateTime)
    is_inside: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class AuditEvent(Base):
    """Lightweight audit trail for authority actions."""

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    detail: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    entity_type: Mapped[str | None] = mapped_column(String(40))
    entity_id: Mapped[int | None] = mapped_column(Integer)
