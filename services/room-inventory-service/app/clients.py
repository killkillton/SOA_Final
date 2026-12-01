import uuid

import httpx

from app.config import settings


def bind_partner_hotel(partner_user_id: uuid.UUID, hotel_id: uuid.UUID) -> None:
    try:
        with httpx.Client(timeout=3.0) as client:
            client.patch(
                f"{settings.auth_service_url}/api/v1/internal/users/{partner_user_id}/hotel",
                headers={"X-Internal-API-Key": settings.internal_api_key},
                json={"hotel_id": str(hotel_id)},
            )
    except httpx.HTTPError:
        pass
