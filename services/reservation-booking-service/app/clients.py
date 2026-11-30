import uuid
from datetime import date

import httpx
from fastapi import HTTPException, status

from app.config import settings


def _internal_headers() -> dict[str, str]:
    return {"X-Internal-API-Key": settings.internal_api_key}


def _raise_upstream_error(resp: httpx.Response, default_detail: str) -> None:
    detail = default_detail
    try:
        detail = resp.json().get("detail", detail)
    except ValueError:
        pass
    code = resp.status_code if 400 <= resp.status_code < 500 else status.HTTP_502_BAD_GATEWAY
    raise HTTPException(status_code=code, detail=detail)


def fetch_quote(
    hotel_id: uuid.UUID,
    room_type_id: uuid.UUID,
    rate_plan_id: uuid.UUID,
    check_in_date: date,
    check_out_date: date,
    rooms_count: int,
    num_adults: int,
    num_children: int,
) -> dict:
    url = f"{settings.room_service_url.rstrip('/')}/api/v1/internal/quote"
    payload = {
        "hotel_id": str(hotel_id),
        "room_type_id": str(room_type_id),
        "rate_plan_id": str(rate_plan_id),
        "check_in_date": check_in_date.isoformat(),
        "check_out_date": check_out_date.isoformat(),
        "rooms_count": rooms_count,
        "num_adults": num_adults,
        "num_children": num_children,
    }
    try:
        resp = httpx.post(url, json=payload, headers=_internal_headers(), timeout=10.0)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Room service unavailable") from exc
    if resp.status_code != status.HTTP_200_OK:
        _raise_upstream_error(resp, "Could not quote room rate")
    return resp.json()


def create_hold(
    booking_id: uuid.UUID,
    room_type_id: uuid.UUID,
    check_in_date: date,
    check_out_date: date,
    rooms_count: int,
) -> dict:
    url = f"{settings.room_service_url.rstrip('/')}/api/v1/internal/holds"
    payload = {
        "booking_id": str(booking_id),
        "room_type_id": str(room_type_id),
        "check_in_date": check_in_date.isoformat(),
        "check_out_date": check_out_date.isoformat(),
        "rooms_count": rooms_count,
    }
    try:
        resp = httpx.post(url, json=payload, headers=_internal_headers(), timeout=10.0)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Room service unavailable") from exc
    if resp.status_code not in (status.HTTP_200_OK, status.HTTP_201_CREATED):
        _raise_upstream_error(resp, "Could not hold room inventory")
    return resp.json()


def confirm_hold(hold_id: str) -> None:
    url = f"{settings.room_service_url.rstrip('/')}/api/v1/internal/holds/{hold_id}/confirm"
    try:
        resp = httpx.post(url, headers=_internal_headers(), timeout=10.0)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Room service unavailable") from exc
    if resp.status_code != status.HTTP_200_OK:
        _raise_upstream_error(resp, "Could not confirm hold")


def release_hold(hold_id: str) -> None:
    url = f"{settings.room_service_url.rstrip('/')}/api/v1/internal/holds/{hold_id}/release"
    try:
        resp = httpx.post(url, headers=_internal_headers(), timeout=10.0)
        if resp.status_code != status.HTTP_200_OK:
            _raise_upstream_error(resp, "Could not release hold")
    except httpx.HTTPError:
        pass


def expire_hold(hold_id: str) -> None:
    url = f"{settings.room_service_url.rstrip('/')}/api/v1/internal/holds/{hold_id}/expire"
    try:
        httpx.post(url, headers=_internal_headers(), timeout=10.0)
    except httpx.HTTPError:
        pass


def trigger_refund(booking_id: uuid.UUID, refund_amount: int, reason: str) -> dict | None:
    url = f"{settings.payment_service_url.rstrip('/')}/api/v1/internal/refunds"
    payload = {
        "booking_id": str(booking_id),
        "refund_amount": refund_amount,
        "reason": reason,
    }
    try:
        resp = httpx.post(url, json=payload, headers=_internal_headers(), timeout=10.0)
    except httpx.HTTPError:
        return None
    if resp.status_code in (status.HTTP_200_OK, status.HTTP_201_CREATED):
        return resp.json()
    return None
