import json
import uuid
from datetime import date

import redis
from fastapi import HTTPException, status
from redis.exceptions import RedisError

from app.config import settings

redis_client = redis.Redis.from_url(settings.redis_url, decode_responses=True)

# Compare token before DEL so an expired lock is never deleted from a newer holder.
_RELEASE_LOCK_LUA = """
if redis.call("get", KEYS[1]) == ARGV[1] then
    return redis.call("del", KEYS[1])
end
return 0
"""


def _city_cache_key(city: str) -> str:
    return f"cache:hotel:{city.strip().lower()}"


def acquire_room_locks(room_type_id: uuid.UUID, dates: list[date], token: str) -> list[str]:
    acquired: list[str] = []
    # Lock dates in ascending order to prevent multi-night deadlocks.
    ordered_dates = sorted(set(dates))
    try:
        for night in ordered_dates:
            key = f"lock:room:{room_type_id}:{night.isoformat()}"
            ok = redis_client.set(key, token, nx=True, px=settings.room_lock_ttl_ms)
            if not ok:
                release_room_locks(acquired, token)
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Room inventory is busy; please retry",
                )
            acquired.append(key)
    except RedisError as exc:
        release_room_locks(acquired, token)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Lock service unavailable",
        ) from exc
    return acquired


def release_room_locks(keys: list[str], token: str) -> None:
    for key in keys:
        try:
            redis_client.eval(_RELEASE_LOCK_LUA, 1, key, token)
        except RedisError:
            pass


def get_cached_city_hotels(city: str) -> list[dict] | None:
    try:
        raw = redis_client.get(_city_cache_key(city))
    except RedisError:
        return None
    if raw is None:
        return None
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, list) else None
    except ValueError:
        return None


def set_cached_city_hotels(city: str, data: list[dict]) -> None:
    try:
        redis_client.setex(_city_cache_key(city), settings.hotel_cache_ttl_seconds, json.dumps(data))
    except RedisError:
        pass


def invalidate_city_hotels_cache(city: str) -> None:
    try:
        redis_client.delete(_city_cache_key(city))
    except RedisError:
        pass
