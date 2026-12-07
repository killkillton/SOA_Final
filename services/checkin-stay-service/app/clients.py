import uuid
from datetime import date

import httpx
from fastapi import HTTPException, status

from app.config import settings


def _internal_headers() -> dict[str, str]:
    return {"X-Internal-API-Key": settings.internal_api_key}


def get_hotel_internal(hotel_id: uuid.UUID) -> dict | None:
    url = f"{settings.room_service_url.rstrip('/')}/api/v1/internal/hotels/{hotel_id}"
    try:
        resp = httpx.get(url, headers=_internal_headers(), timeout=5.0)
    except httpx.HTTPError:
        return None
    if resp.status_code != status.HTTP_200_OK:
        return None
    return resp.json()


def list_partner_hotels_internal(partner_user_id: uuid.UUID) -> list[dict]:
    url = f"{settings.room_service_url.rstrip('/')}/api/v1/internal/hotels/by-partner/{partner_user_id}"
    try:
        resp = httpx.get(url, headers=_internal_headers(), timeout=5.0)
    except httpx.HTTPError:
        return []
    if resp.status_code != status.HTTP_200_OK:
        return []
    return resp.json()


def update_physical_room_status(
    physical_room_id: uuid.UUID,
    new_status: str,
    expected_hotel_id: uuid.UUID | None = None,
) -> None:
    url = f"{settings.room_service_url.rstrip('/')}/api/v1/internal/physical-rooms/{physical_room_id}/status"
    body: dict[str, str] = {"status": new_status}
    if expected_hotel_id is not None:
        body["expected_hotel_id"] = str(expected_hotel_id)
    try:
        resp = httpx.patch(url, json=body, headers=_internal_headers(), timeout=10.0)
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Room service unavailable",
        ) from exc
    if resp.status_code != status.HTTP_200_OK:
        detail = "Failed to update physical room status"
        try:
            detail = resp.json().get("detail", detail)
        except ValueError:
            pass
        code = resp.status_code if 400 <= resp.status_code < 500 else status.HTTP_502_BAD_GATEWAY
        raise HTTPException(status_code=code, detail=detail)


def get_booking(booking_id: uuid.UUID) -> dict:
    url = f"{settings.booking_service_url.rstrip('/')}/api/v1/internal/bookings/{booking_id}"
    try:
        resp = httpx.get(url, headers=_internal_headers(), timeout=10.0)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Booking service unavailable") from exc
    if resp.status_code != status.HTTP_200_OK:
        raise HTTPException(status_code=resp.status_code, detail="Booking not found")
    return resp.json()


def mark_booking_checked_in(booking_id: uuid.UUID) -> None:
    url = f"{settings.booking_service_url.rstrip('/')}/api/v1/internal/bookings/{booking_id}/check-in"
    try:
        resp = httpx.post(url, headers=_internal_headers(), timeout=10.0)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Booking service unavailable") from exc
    if resp.status_code != status.HTTP_200_OK:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Failed to mark booking checked in")


def complete_booking(booking_id: uuid.UUID) -> None:
    url = f"{settings.booking_service_url.rstrip('/')}/api/v1/internal/bookings/{booking_id}/complete"
    try:
        resp = httpx.post(url, headers=_internal_headers(), timeout=10.0)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Booking service unavailable") from exc
    if resp.status_code != status.HTTP_200_OK:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Failed to mark booking completed")


def create_extra_charge_payment(booking_id: uuid.UUID, hotel_id: uuid.UUID, amount: int, gateway: str) -> dict:
    url = f"{settings.payment_service_url.rstrip('/')}/api/v1/internal/payments/extra-charge"
    try:
        resp = httpx.post(
            url,
            json={
                "booking_id": str(booking_id),
                "hotel_id": str(hotel_id),
                "amount": amount,
                "gateway": gateway,
            },
            headers=_internal_headers(),
            timeout=10.0,
        )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Payment service unavailable") from exc
    if resp.status_code not in (status.HTTP_200_OK, status.HTTP_201_CREATED):
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Failed to record extra charge payment")
    return resp.json()


def list_hotel_physical_rooms_internal(hotel_id: uuid.UUID) -> list[dict]:
    url = f"{settings.room_service_url.rstrip('/')}/api/v1/internal/hotels/{hotel_id}/physical-rooms"
    try:
        resp = httpx.get(url, headers=_internal_headers(), timeout=10.0)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Room service unavailable") from exc
    if resp.status_code != status.HTTP_200_OK:
        raise HTTPException(
            status_code=resp.status_code if 400 <= resp.status_code < 500 else status.HTTP_502_BAD_GATEWAY,
            detail="Failed to fetch hotel physical rooms",
        )
    return resp.json()


def list_hotel_bookings_internal(
    hotel_id: uuid.UUID,
    start_date: date | None = None,
    end_date: date | None = None,
) -> list[dict]:
    url = f"{settings.booking_service_url.rstrip('/')}/api/v1/internal/bookings/by-hotel/{hotel_id}"
    params: dict[str, str] = {}
    if start_date is not None:
        params["start_date"] = start_date.isoformat()
    if end_date is not None:
        params["end_date"] = end_date.isoformat()
    try:
        resp = httpx.get(url, params=params, headers=_internal_headers(), timeout=10.0)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Booking service unavailable") from exc
    if resp.status_code != status.HTTP_200_OK:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Failed to fetch hotel bookings")
    return resp.json()


def get_user_internal(user_id: uuid.UUID) -> dict | None:
    url = f"{settings.auth_service_url.rstrip('/')}/api/v1/internal/users/{user_id}"
    try:
        resp = httpx.get(url, headers=_internal_headers(), timeout=2.0)
    except httpx.HTTPError:
        return None
    if resp.status_code != status.HTTP_200_OK:
        return None
    return resp.json()


def get_hotel_service_internal(hotel_id: uuid.UUID, service_id: uuid.UUID) -> dict:
    url = f"{settings.room_service_url.rstrip('/')}/api/v1/internal/hotels/{hotel_id}/services/{service_id}"
    try:
        resp = httpx.get(url, headers=_internal_headers(), timeout=5.0)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Room service unavailable") from exc
    if resp.status_code == status.HTTP_404_NOT_FOUND:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Hotel service not found for this hotel",
        )
    if resp.status_code != status.HTTP_200_OK:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Failed to fetch hotel service")
    return resp.json()
