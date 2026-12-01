import uuid

import httpx
from fastapi import HTTPException, status

from app.config import settings


def _internal_headers() -> dict[str, str]:
    return {"X-Internal-API-Key": settings.internal_api_key}


def get_booking(booking_id: uuid.UUID) -> dict:
    url = f"{settings.booking_service_url.rstrip('/')}/api/v1/internal/bookings/{booking_id}"
    try:
        resp = httpx.get(url, headers=_internal_headers(), timeout=10.0)
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Booking service unavailable",
        ) from exc
    if resp.status_code != status.HTTP_200_OK:
        detail = "Booking not found"
        try:
            detail = resp.json().get("detail", detail)
        except ValueError:
            pass
        raise HTTPException(status_code=resp.status_code, detail=detail)
    return resp.json()


def mark_booking_paid(
    booking_id: uuid.UUID,
    paid_amount: int,
    payment_id: uuid.UUID,
    allow_expired_recovery: bool = False,
) -> dict:
    url = f"{settings.booking_service_url.rstrip('/')}/api/v1/internal/bookings/{booking_id}/mark-paid"
    try:
        resp = httpx.post(
            url,
            json={
                "paid_amount": paid_amount,
                "payment_id": str(payment_id),
                "allow_expired_recovery": allow_expired_recovery,
            },
            headers=_internal_headers(),
            timeout=10.0,
        )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Booking service unavailable",
        ) from exc
    if resp.status_code != status.HTTP_200_OK:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Failed to mark booking paid")
    return resp.json()


def mark_booking_overpaid_conflict(booking_id: uuid.UUID) -> None:
    url = f"{settings.booking_service_url.rstrip('/')}/api/v1/internal/bookings/{booking_id}/mark-overpaid-conflict"
    try:
        httpx.post(url, headers=_internal_headers(), timeout=10.0)
    except httpx.HTTPError:
        pass


def get_hotel(hotel_id: uuid.UUID) -> dict:
    url = f"{settings.room_service_url.rstrip('/')}/api/v1/internal/hotels/{hotel_id}"
    try:
        resp = httpx.get(url, headers=_internal_headers(), timeout=10.0)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Room service unavailable") from exc
    if resp.status_code != status.HTTP_200_OK:
        raise HTTPException(status_code=resp.status_code, detail="Hotel not found")
    return resp.json()


def try_rehold_room(
    booking_id: uuid.UUID,
    room_type_id: str,
    check_in_date: str,
    check_out_date: str,
    rooms_count: int,
) -> dict | None:
    url = f"{settings.room_service_url.rstrip('/')}/api/v1/internal/holds"
    try:
        resp = httpx.post(
            url,
            json={
                "booking_id": str(booking_id),
                "room_type_id": room_type_id,
                "check_in_date": check_in_date,
                "check_out_date": check_out_date,
                "rooms_count": rooms_count,
            },
            headers=_internal_headers(),
            timeout=10.0,
        )
    except httpx.HTTPError:
        return None
    if resp.status_code in (status.HTTP_200_OK, status.HTTP_201_CREATED):
        return resp.json()
    return None


def confirm_hold(hold_id: str) -> None:
    url = f"{settings.room_service_url.rstrip('/')}/api/v1/internal/holds/{hold_id}/confirm"
    try:
        httpx.post(url, headers=_internal_headers(), timeout=10.0)
    except httpx.HTTPError:
        pass


def release_hold(hold_id: str) -> None:
    url = f"{settings.room_service_url.rstrip('/')}/api/v1/internal/holds/{hold_id}/release"
    try:
        httpx.post(url, headers=_internal_headers(), timeout=10.0)
    except httpx.HTTPError:
        pass


def get_user_internal(user_id: uuid.UUID) -> dict | None:
    url = f"{settings.auth_service_url.rstrip('/')}/api/v1/internal/users/{user_id}"
    try:
        resp = httpx.get(url, headers=_internal_headers(), timeout=5.0)
    except httpx.HTTPError:
        return None
    if resp.status_code == status.HTTP_200_OK:
        return resp.json()
    return None
