"""Test fixtures: an isolated file-backed SQLite database per test session."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

_TMP = tempfile.mkdtemp(prefix="sts-tests-")
# Point the app at a throwaway database and model file *before* app.config is
# imported anywhere, so the settings singleton picks these up.
os.environ["STS_DATABASE_URL"] = f"sqlite:///{Path(_TMP) / 'test.db'}"
os.environ["STS_MODEL_PATH"] = str(Path(_TMP) / "risk_model.json")

from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    GeoFence,
    SafetyService,
    ServiceType,
    ZoneCategory,
    ZoneShape,
)
from app.services.geofence import CATEGORY_RISK  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _database():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def restricted_zone(db):
    """A restricted circular fence around a known point."""
    zone = GeoFence(
        name="Test Restricted Area",
        category=ZoneCategory.RESTRICTED,
        shape=ZoneShape.CIRCLE,
        risk_weight=CATEGORY_RISK[ZoneCategory.RESTRICTED],
        center_lat=13.10,
        center_lng=80.30,
        radius_m=1000,
    )
    db.add(zone)
    db.commit()
    db.refresh(zone)
    yield zone
    db.delete(zone)
    db.commit()


@pytest.fixture()
def hospital(db):
    service = SafetyService(
        name="Test General Hospital",
        service_type=ServiceType.HOSPITAL,
        lat=13.08,
        lng=80.27,
        phone="108",
    )
    db.add(service)
    db.commit()
    db.refresh(service)
    yield service
    db.delete(service)
    db.commit()


def register(client, email, password="secret123", role="tourist", name="Test User"):
    response = client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "full_name": name, "role": role},
    )
    assert response.status_code == 201, response.text
    return response.json()


def auth_header(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def tourist(client):
    import uuid

    return register(client, f"tourist-{uuid.uuid4().hex[:8]}@test.com", name="Test Tourist")


@pytest.fixture()
def authority(client):
    import uuid

    return register(
        client,
        f"officer-{uuid.uuid4().hex[:8]}@test.com",
        role="authority",
        name="Test Officer",
    )
