import threading
import time

import redis

from .config import settings

redis_client = redis.from_url(
    settings.redis_url,
    decode_responses=True,
    socket_connect_timeout=1,
    socket_timeout=1,
)

_lock = threading.Lock()
_memory_windows: dict[str, tuple[int, float]] = {}


def reset_memory_limiter() -> None:
    with _lock:
        _memory_windows.clear()


def check_rate_limit(
    client_ip: str,
    limit: int | None = None,
    window_seconds: int | None = None,
) -> tuple[bool, int]:
    max_requests = limit if limit is not None else settings.rate_limit_requests
    window = window_seconds if window_seconds is not None else settings.rate_limit_window_seconds
    if max_requests <= 0:
        return True, 0

    key = f"gw:rl:{client_ip}"
    try:
        current = int(redis_client.incr(key))
        if current == 1:
            redis_client.expire(key, window)
        remaining = max(0, max_requests - current)
        return current <= max_requests, remaining
    except Exception:
        # Fallback keeps gateway operational if Redis restarts or is absent in tests.
        now = time.monotonic()
        with _lock:
            count, expires_at = _memory_windows.get(key, (0, 0.0))
            if now >= expires_at:
                count = 0
                expires_at = now + window
            count += 1
            _memory_windows[key] = (count, expires_at)
            remaining = max(0, max_requests - count)
            return count <= max_requests, remaining
