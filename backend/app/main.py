"""Smart Tourist Safety Monitoring System — API entrypoint."""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .database import init_db
from .realtime import hub
from .routers import alerts, auth, dashboard, services, sos, tracking, trips, ws, zones
from .services.risk_engine import get_model


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    model = get_model()  # trains and persists on first boot
    app.state.model_version = model.version
    yield


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description=(
        "Real-time tourist safety platform combining GPS tracking, dynamic "
        "geo-fencing, AI-based risk prediction, SOS emergency response and "
        "location-based emergency services."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for module in (auth, tracking, zones, sos, alerts, services, trips, dashboard, ws):
    app.include_router(module.router, prefix=settings.api_prefix)


@app.get("/api/health", tags=["system"])
def health():
    model = get_model()
    return {
        "status": "ok",
        "service": settings.app_name,
        "model_version": model.version,
        "model_trained_at": model.trained_at,
        "realtime": hub.stats(),
    }


@app.get("/", include_in_schema=False)
def root():
    return {
        "service": settings.app_name,
        "docs": "/docs",
        "health": "/api/health",
    }
