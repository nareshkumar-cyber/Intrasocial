import asyncio
import json
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Set
from fastapi import WebSocket

from app.core.config import get_settings

try:
    import redis.asyncio as aioredis
except ImportError:
    aioredis = None


class RealtimeHub:
    """Manages authenticated WebSocket connections, presence, and Redis Pub/Sub distribution."""

    def __init__(self) -> None:
        # org_id -> user_id -> set of WebSocket connections
        self._connections: Dict[str, Dict[str, Set[WebSocket]]] = defaultdict(lambda: defaultdict(set))
        self._presence_last_seen: Dict[str, datetime] = {}
        self._redis: Optional[Any] = None

    async def get_redis(self):
        if self._redis is not None:
            return self._redis
        settings = get_settings()
        if settings.is_redis_configured and aioredis is not None:
            self._redis = aioredis.from_url(settings.redis_url, decode_responses=True)
        return self._redis

    async def connect(self, org_id: str, user_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections[org_id][user_id].add(websocket)
        self._presence_last_seen[f"{org_id}:{user_id}"] = datetime.now(timezone.utc)
        redis_client = await self.get_redis()
        if redis_client:
            await redis_client.setex(f"presence:{org_id}:{user_id}", 120, "online")

    async def disconnect(self, org_id: str, user_id: str, websocket: WebSocket) -> None:
        conns = self._connections[org_id].get(user_id)
        if conns:
            conns.discard(websocket)
            if not conns:
                self._connections[org_id].pop(user_id, None)
                self._presence_last_seen[f"{org_id}:{user_id}"] = datetime.now(timezone.utc)
                redis_client = await self.get_redis()
                if redis_client:
                    await redis_client.delete(f"presence:{org_id}:{user_id}")

    async def broadcast_to_users(self, org_id: str, user_ids: Set[str], event: Dict[str, Any]) -> None:
        payload = json.dumps(event, default=str)
        redis_client = await self.get_redis()
        if redis_client:
            await redis_client.publish(f"intrasocial:org:{org_id}", json.dumps({"targets": list(user_ids), "event": event}, default=str))

        for uid in user_ids:
            for ws in list(self._connections[org_id].get(uid, set())):
                try:
                    await ws.send_text(payload)
                except Exception:
                    await self.disconnect(org_id, uid, ws)

    async def broadcast_to_all(self, event: Dict[str, Any]) -> None:
        payload = json.dumps(event, default=str)
        for org_id, users_map in list(self._connections.items()):
            for uid, sockets in list(users_map.items()):
                for ws in list(sockets):
                    try:
                        await ws.send_text(payload)
                    except Exception:
                        await self.disconnect(org_id, uid, ws)

    def get_online_users(self, org_id: str) -> Dict[str, Any]:
        online = [uid for uid, sockets in self._connections[org_id].items() if sockets]
        return {
            "online_user_ids": online,
            "last_seen": {
                k.split(":", 1)[1]: v.isoformat()
                for k, v in self._presence_last_seen.items()
                if k.startswith(f"{org_id}:")
            },
        }


realtime_hub = RealtimeHub()
