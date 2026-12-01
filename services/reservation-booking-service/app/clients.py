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


def release_hold(hold_id: str, from_date: date | None = None) -> None:
    url = f"{settings.room_service_url.rstrip('/')}/api/v1/internal/holds/{hold_id}/release"
    body = {"from_date": from_date.isoformat()} if from_date is not None else None
    try:
        resp = httpx.post(url, json=body, headers=_internal_headers(), timeout=10.0)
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


def get_stays_by_booking(booking_id: uuid.UUID) -> list[dict]:
    url = f"{settings.stay_service_url.rstrip('/')}/api/v1/internal/stays/by-booking/{booking_id}"
    try:
        resp = httpx.get(url, headers=_internal_headers(), timeout=5.0)
    except httpx.HTTPError:
        return []
    if resp.status_code != status.HTTP_200_OK:
        return []
    return resp.json()


def invalidate_stays_for_booking(booking_id: uuid.UUID, reason_status: str = "CANCELLED") -> list[dict]:
    url = f"{settings.stay_service_url.rstrip('/')}/api/v1/internal/stays/by-booking/{booking_id}/invalidate"
    try:
        resp = httpx.post(
            url,
            json={"reason_status": reason_status},
            headers=_internal_headers(),
            timeout=5.0,
        )
    except httpx.HTTPError:
        return []
    if resp.status_code == status.HTTP_409_CONFLICT:
        _raise_upstream_error(resp, "Cannot invalidate checked-in stay")
    if resp.status_code != status.HTTP_200_OK:
        return []
    return resp.json()


def register_vat_invoice_internal(
    booking_id: uuid.UUID,
    vat_info: dict,
    subtotal_amount: int,
    vat_amount: int,
    total_amount: int,
) -> dict | None:
    url = f"{settings.payment_service_url.rstrip('/')}/api/v1/internal/vat-invoices/register"
    payload = {
        "booking_id": str(booking_id),
        "buyer_name": vat_info["buyer_name"],
        "buyer_tax_code": vat_info["buyer_tax_code"],
        "buyer_address": vat_info["buyer_address"],
        "receiver_email": vat_info["receiver_email"],
        "subtotal_amount": subtotal_amount,
        "vat_amount": vat_amount,
        "total_amount": total_amount,
    }
    try:
        resp = httpx.post(url, json=payload, headers=_internal_headers(), timeout=10.0)
    except httpx.HTTPError:
        return None
    if resp.status_code in (status.HTTP_200_OK, status.HTTP_201_CREATED):
        return resp.json()
    return None


def trigger_cancel_settlement(
    booking_id: uuid.UUID,
    refund_amount: int,
    retained_penalty_amount: int,
    reason: str | None = None,
    simulate_gateway_failure: bool = False,
) -> dict | None:
    url = f"{settings.payment_service_url.rstrip('/')}/api/v1/internal/bookings/{booking_id}/cancel-settlement"
    payload = {
        "booking_id": str(booking_id),
        "refund_amount": refund_amount,
        "retained_penalty_amount": retained_penalty_amount,
        "reason": reason,
        "simulate_gateway_failure": simulate_gateway_failure,
    }
    try:
        resp = httpx.post(url, json=payload, headers=_internal_headers(), timeout=10.0)
    except httpx.HTTPError:
        return None
    if resp.status_code == status.HTTP_200_OK:
        return resp.json()
    return None


def trigger_modify_settlement(
    booking_id: uuid.UUID,
    new_room_subtotal: int,
    new_service_charge: int,
    new_vat_amount: int,
    new_total_amount: int,
    refund_amount: int = 0,
    reason: str | None = None,
) -> dict | None:
    url = f"{settings.payment_service_url.rstrip('/')}/api/v1/internal/bookings/{booking_id}/modify-settlement"
    payload = {
        "booking_id": str(booking_id),
        "new_room_subtotal": new_room_subtotal,
        "new_service_charge": new_service_charge,
        "new_vat_amount": new_vat_amount,
        "new_total_amount": new_total_amount,
        "refund_amount": refund_amount,
        "reason": reason,
    }
    try:
        resp = httpx.post(url, json=payload, headers=_internal_headers(), timeout=10.0)
    except httpx.HTTPError:
        return None
    if resp.status_code == status.HTTP_200_OK:
        return resp.json()
    return None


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
