import json
import secrets
import uuid

import redis
from fastapi import HTTPException, status
from redis.exceptions import RedisError

from app.config import settings

redis_client = redis.Redis.from_url(settings.redis_url, decode_responses=True)


def get_idempotency_booking_id(idempotency_key: str) -> uuid.UUID | None:
    try:
        raw = redis_client.get(f"idem:{idempotency_key}")
    except RedisError:
        return None
    if raw is None:
        return None
    try:
        return uuid.UUID(raw)
    except ValueError:
        return None


def set_idempotency_booking_id(idempotency_key: str, booking_id: uuid.UUID) -> None:
    try:
        redis_client.setex(f"idem:{idempotency_key}", settings.idempotency_ttl_seconds, str(booking_id))
    except RedisError:
        pass


def _otp_key(purpose: str, user_id: uuid.UUID, ref_id: uuid.UUID) -> str:
    return f"otp:{purpose}:{user_id}:{ref_id}"


def generate_and_store_otp(purpose: str, user_id: uuid.UUID, ref_id: uuid.UUID) -> str:
    code = f"{secrets.randbelow(1000000):06d}"
    payload = json.dumps({"otp_code": code, "attempts": 0})
    try:
        redis_client.setex(_otp_key(purpose, user_id, ref_id), settings.otp_ttl_seconds, payload)
    except RedisError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="OTP store unavailable") from exc
    return code


def verify_otp(purpose: str, user_id: uuid.UUID, ref_id: uuid.UUID, submitted_code: str) -> None:
    key = _otp_key(purpose, user_id, ref_id)
    try:
        raw = redis_client.get(key)
    except RedisError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="OTP store unavailable") from exc

    if raw is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="OTP expired or not requested")

    data = json.loads(raw)
    if secrets.compare_digest(str(data["otp_code"]), submitted_code.strip()):
        try:
            redis_client.delete(key)
        except RedisError:
            pass
        return

    attempts = int(data.get("attempts", 0)) + 1
    if attempts >= settings.otp_max_attempts:
        try:
            redis_client.delete(key)
        except RedisError:
            pass
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OTP invalidated after too many invalid attempts",
        )

    data["attempts"] = attempts
    try:
        remaining_ttl = redis_client.ttl(key) if hasattr(redis_client, "ttl") else settings.otp_ttl_seconds
        ttl = remaining_ttl if isinstance(remaining_ttl, int) and remaining_ttl > 0 else settings.otp_ttl_seconds
        redis_client.setex(key, ttl, json.dumps(data))
    except RedisError:
        pass
    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid OTP code")
