"""Real-time monitoring channel.

Clients connect to `/api/ws?token=<jwt>`. Authorities receive every tracking
update, alert and SOS; tourists receive only events addressed to them.
"""
from __future__ import annotations

import asyncio
import contextlib

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from ..database import SessionLocal
from ..deps import user_from_token
from ..realtime import hub

router = APIRouter(tags=["realtime"])

WS_POLICY_VIOLATION = 1008


@router.websocket("/ws")
async def monitoring_socket(websocket: WebSocket, token: str = Query(default="")):
    db = SessionLocal()
    try:
        user = user_from_token(db, token) if token else None
    finally:
        db.close()

    if user is None:
        await websocket.close(code=WS_POLICY_VIOLATION, reason="Invalid or missing token")
        return

    conn = await hub.connect(websocket, user_id=user.id, role=user.role.value)
    await websocket.send_json(
        {
            "event": "connected",
            "data": {
                "user_id": user.id,
                "role": user.role.value,
                "full_name": user.full_name,
                "subscribers": hub.stats(),
            },
        }
    )

    try:
        while True:
            # The socket is server-push; reading keeps it open and lets the
            # client heartbeat so dead connections are reaped promptly.
            message = await websocket.receive_text()
            if message == "ping":
                await websocket.send_json({"event": "pong", "data": {}})
    except WebSocketDisconnect:
        pass
    except (RuntimeError, asyncio.CancelledError):
        pass
    finally:
        await hub.disconnect(conn)
        with contextlib.suppress(Exception):
            await websocket.close()
