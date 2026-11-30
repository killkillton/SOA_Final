import secrets
import uuid
from dataclasses import dataclass

import httpx
from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import settings

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthUser:
    user_id: uuid.UUID
    email: str
    role: str
    customer_segment: str | None
    student_verified: bool
    hotel_id: uuid.UUID | None
    is_active: bool


def _verify_with_auth_service(token: str) -> AuthUser:
    url = f"{settings.auth_service_url.rstrip('/')}/api/v1/auth/verify"
    try:
        resp = httpx.get(url, headers={"Authorization": f"Bearer {token}"}, timeout=5.0)
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Auth service unavailable",
        ) from exc

    if resp.status_code in (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN):
        detail = "Unauthorized"
        try:
            detail = resp.json().get("detail", detail)
        except ValueError:
            pass
        raise HTTPException(status_code=resp.status_code, detail=detail)

    if resp.status_code != status.HTTP_200_OK:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Auth service verification failed",
        )

    data = resp.json()
    return AuthUser(
        user_id=uuid.UUID(data["user_id"]),
        email=data["email"],
        role=data["role"],
        customer_segment=data.get("customer_segment"),
        student_verified=bool(data.get("student_verified", False)),
        hotel_id=uuid.UUID(data["hotel_id"]) if data.get("hotel_id") else None,
        is_active=bool(data.get("is_active", True)),
    )


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> AuthUser:
    if creds is None or not creds.credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing bearer token")
    return _verify_with_auth_service(creds.credentials)


def get_optional_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> AuthUser | None:
    if creds is None or not creds.credentials:
        return None
    return _verify_with_auth_service(creds.credentials)


def require_roles(*allowed_roles: str):
    def _dependency(current_user: AuthUser = Depends(get_current_user)) -> AuthUser:
        if current_user.role not in allowed_roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
        return current_user

    return _dependency


def verify_internal_api_key(
    x_internal_api_key: str | None = Header(default=None, alias="X-Internal-API-Key"),
) -> None:
    if x_internal_api_key is None or not secrets.compare_digest(x_internal_api_key, settings.internal_api_key):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid internal API key")
