"""Pydantic request/response models."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from .models import (
    AlertType,
    IncidentStatus,
    RiskLevel,
    ServiceType,
    Severity,
    UserRole,
    ZoneCategory,
    ZoneShape,
)


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --------------------------------------------------------------------------- auth
class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)
    full_name: str = Field(min_length=2, max_length=120)
    phone: str | None = Field(default=None, max_length=32)
    role: UserRole = UserRole.TOURIST
    nationality: str | None = None
    emergency_contact_name: str | None = None
    emergency_contact_phone: str | None = None


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class ProfileOut(ORMModel):
    digital_id: str
    nationality: str | None = None
    document_no: str | None = None
    emergency_contact_name: str | None = None
    emergency_contact_phone: str | None = None
    blood_group: str | None = None
    medical_notes: str | None = None
    tracking_enabled: bool = True


class ProfileUpdate(BaseModel):
    nationality: str | None = None
    document_no: str | None = None
    emergency_contact_name: str | None = None
    emergency_contact_phone: str | None = None
    blood_group: str | None = None
    medical_notes: str | None = None
    tracking_enabled: bool | None = None


class UserOut(ORMModel):
    id: int
    email: EmailStr
    full_name: str
    phone: str | None = None
    role: UserRole
    is_active: bool
    created_at: datetime
    profile: ProfileOut | None = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# ------------------------------------------------------------------------ geofence
class GeoFenceBase(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    description: str | None = None
    category: ZoneCategory = ZoneCategory.CAUTION
    shape: ZoneShape = ZoneShape.CIRCLE
    risk_weight: float = Field(default=0.5, ge=0.0, le=1.0)
    center_lat: float | None = Field(default=None, ge=-90, le=90)
    center_lng: float | None = Field(default=None, ge=-180, le=180)
    radius_m: float | None = Field(default=None, gt=0)
    polygon: list[list[float]] | None = None
    is_active: bool = True


class GeoFenceCreate(GeoFenceBase):
    pass


class GeoFenceUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    category: ZoneCategory | None = None
    risk_weight: float | None = Field(default=None, ge=0.0, le=1.0)
    center_lat: float | None = None
    center_lng: float | None = None
    radius_m: float | None = None
    polygon: list[list[float]] | None = None
    is_active: bool | None = None


class GeoFenceOut(ORMModel, GeoFenceBase):
    id: int
    created_at: datetime


# ------------------------------------------------------------------------ tracking
class LocationIn(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    accuracy_m: float | None = Field(default=None, ge=0)
    speed_kmh: float | None = Field(default=None, ge=0)
    battery_pct: float | None = Field(default=None, ge=0, le=100)
    recorded_at: datetime | None = None


class PingOut(ORMModel):
    id: int
    tourist_id: int
    lat: float
    lng: float
    accuracy_m: float | None = None
    speed_kmh: float | None = None
    battery_pct: float | None = None
    recorded_at: datetime
    risk_score: float
    risk_level: RiskLevel
    risk_factors: dict = {}
    zone_ids: list = []


class AlertOut(ORMModel):
    id: int
    tourist_id: int
    zone_id: int | None = None
    alert_type: AlertType
    severity: Severity
    message: str
    lat: float | None = None
    lng: float | None = None
    risk_score: float | None = None
    created_at: datetime
    acknowledged: bool


class TrackingResult(BaseModel):
    """What the tourist app gets back after every GPS ping."""

    ping: PingOut
    risk_score: float
    risk_level: RiskLevel
    safety_score: int = Field(description="0-100, higher is safer")
    factors: dict
    zones: list[GeoFenceOut]
    alerts: list[AlertOut]
    recommendations: list[str]


# ----------------------------------------------------------------------------- sos
class SOSCreate(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    message: str | None = None


class SOSUpdate(BaseModel):
    status: IncidentStatus
    response_notes: str | None = None


class TouristBrief(ORMModel):
    id: int
    full_name: str
    email: EmailStr
    phone: str | None = None
    profile: ProfileOut | None = None


class SOSOut(ORMModel):
    id: int
    tourist_id: int
    lat: float
    lng: float
    message: str | None = None
    status: IncidentStatus
    created_at: datetime
    responder_id: int | None = None
    response_notes: str | None = None
    resolved_at: datetime | None = None
    nearest_services: list = []
    tourist: TouristBrief | None = None


# ------------------------------------------------------------------------ services
class SafetyServiceOut(ORMModel):
    id: int
    name: str
    service_type: ServiceType
    lat: float
    lng: float
    phone: str | None = None
    address: str | None = None
    open_24x7: bool


class NearbyService(SafetyServiceOut):
    distance_m: float


class SafetyServiceCreate(BaseModel):
    name: str
    service_type: ServiceType
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    phone: str | None = None
    address: str | None = None
    open_24x7: bool = True


# --------------------------------------------------------------------------- trips
class TripCreate(BaseModel):
    destination: str = Field(min_length=2, max_length=160)
    start_date: datetime | None = None
    end_date: datetime | None = None
    itinerary: list[dict] = []


class TripOut(ORMModel):
    id: int
    tourist_id: int
    destination: str
    start_date: datetime
    end_date: datetime | None = None
    is_active: bool
    itinerary: list
    created_at: datetime


# ----------------------------------------------------------------------- dashboard
class MonitoredTourist(BaseModel):
    id: int
    full_name: str
    email: EmailStr
    phone: str | None = None
    digital_id: str | None = None
    nationality: str | None = None
    lat: float | None = None
    lng: float | None = None
    risk_score: float = 0.0
    risk_level: RiskLevel = RiskLevel.SAFE
    safety_score: int = 100
    last_seen: datetime | None = None
    is_stale: bool = False
    battery_pct: float | None = None
    active_zones: list[str] = []
    open_sos: bool = False


class DashboardStats(BaseModel):
    total_tourists: int
    active_tourists: int
    stale_tourists: int
    open_incidents: int
    unacknowledged_alerts: int
    zones_total: int
    high_risk_tourists: int
    avg_safety_score: float
    risk_distribution: dict[str, int]
    alerts_last_24h: int
    alerts_by_type: dict[str, int]


class ModelInfo(BaseModel):
    version: str
    features: list[str]
    weights: dict[str, float]
    bias: float
    trained_at: str
    training_samples: int
    accuracy: float


class RiskSimulationRequest(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    hour: int | None = Field(default=None, ge=0, le=23)
    speed_kmh: float = 4.0
    battery_pct: float = 80.0
    minutes_since_last_ping: float = 2.0
