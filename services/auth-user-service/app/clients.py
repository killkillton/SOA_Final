import uuid

import httpx

from app.config import settings


def _internal_headers() -> dict[str, str]:
    return {"X-Internal-API-Key": settings.internal_api_key}


def get_hotel_internal(hotel_id: uuid.UUID) -> dict | None:
    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.get(
                f"{settings.room_service_url}/api/v1/internal/hotels/{hotel_id}",
                headers=_internal_headers(),
            )
    except httpx.HTTPError:
        return None
    if resp.status_code != 200:
        return None
    return resp.json()


def list_partner_hotels_internal(partner_user_id: uuid.UUID) -> list[dict]:
    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.get(
                f"{settings.room_service_url}/api/v1/internal/hotels/by-partner/{partner_user_id}",
                headers=_internal_headers(),
            )
    except httpx.HTTPError:
        return []
    if resp.status_code != 200:
        return []
    return resp.json()


def send_notification_internal(
    user_id: uuid.UUID,
    notif_type: str,
    recipient_email: str,
    subject: str,
    body: str,
) -> None:
    try:
        with httpx.Client(timeout=5.0) as client:
            client.post(
                f"{settings.notification_service_url}/api/v1/internal/notifications/send",
                headers=_internal_headers(),
                json={
                    "user_id": str(user_id),
                    "type": notif_type,
                    "recipient_email": recipient_email,
                    "subject": subject,
                    "body": body,
                },
            )
    except httpx.HTTPError:
        pass
