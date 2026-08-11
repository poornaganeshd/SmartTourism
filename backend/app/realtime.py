"""In-process publish/subscribe hub backing the live WebSocket feeds.

Two audiences receive events:

* **authorities** — every tracking update, alert and SOS across all tourists,
  which is what drives the live monitoring dashboard;
* **tourists** — only the events addressed to them (their own alerts, and any
  responder action on their SOS).
"""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import Any

from fastapi import WebSocket


def _encode(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {k: _encode(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_encode(v) for v in value]
    return value


@dataclass
class Connection:
    websocket: WebSocket
    user_id: int
    role: str


@dataclass
class ConnectionHub:
    connections: list[Connection] = field(default_factory=list)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    async def connect(self, websocket: WebSocket, user_id: int, role: str) -> Connection:
        await websocket.accept()
        conn = Connection(websocket=websocket, user_id=user_id, role=role)
        async with self._lock:
            self.connections.append(conn)
        return conn

    async def disconnect(self, conn: Connection) -> None:
        async with self._lock:
            if conn in self.connections:
                self.connections.remove(conn)

    async def _send(self, conn: Connection, payload: str) -> bool:
        try:
            await conn.websocket.send_text(payload)
            return True
        except Exception:
            return False

    async def _broadcast(self, targets: list[Connection], event: str, data: Any) -> None:
        if not targets:
            return
        payload = json.dumps({"event": event, "data": _encode(data)})
        results = await asyncio.gather(
            *(self._send(conn, payload) for conn in targets), return_exceptions=True
        )
        dead = [conn for conn, ok in zip(targets, results) if ok is not True]
        for conn in dead:
            await self.disconnect(conn)

    async def broadcast_to_authorities(self, event: str, data: Any) -> None:
        targets = [c for c in list(self.connections) if c.role == "authority"]
        await self._broadcast(targets, event, data)

    async def send_to_user(self, user_id: int, event: str, data: Any) -> None:
        targets = [c for c in list(self.connections) if c.user_id == user_id]
        await self._broadcast(targets, event, data)

    async def broadcast_all(self, event: str, data: Any) -> None:
        await self._broadcast(list(self.connections), event, data)

    def stats(self) -> dict[str, int]:
        return {
            "total": len(self.connections),
            "authorities": sum(1 for c in self.connections if c.role == "authority"),
            "tourists": sum(1 for c in self.connections if c.role == "tourist"),
        }


hub = ConnectionHub()


def publish(coro) -> None:
    """Fire-and-forget a hub broadcast from inside a running event loop."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        coro.close()
        return
    loop.create_task(coro)
