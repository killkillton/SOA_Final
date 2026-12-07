from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
import httpx

from .config import settings
from .rate_limit import check_rate_limit

app = FastAPI(title="Hotel Booking API Gateway", version="1.0.0")

raw_origins = [origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()]
allow_all = "*" in raw_origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if allow_all else raw_origins,
    allow_credentials=not allow_all,
    allow_methods=["*"],
    allow_headers=["*"],
)

HOP_BY_HOP_HEADERS = {
    "host",
    "content-length",
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "content-encoding",
}

ROUTE_PREFIXES: list[tuple[str, str]] = [
    ("/api/v1/admin/users", "auth_service_url"),
    ("/api/v1/admin/student-verifications", "auth_service_url"),
    ("/api/v1/admin/hotels", "room_service_url"),
    ("/api/v1/admin/payments", "payment_service_url"),
    ("/api/v1/admin/payouts", "payment_service_url"),
    ("/api/v1/admin/refunds", "payment_service_url"),
    ("/api/v1/auth", "auth_service_url"),
    ("/api/v1/users", "auth_service_url"),
    ("/api/v1/staff/floor-map", "stay_service_url"),
    ("/api/v1/staff/room-rack", "stay_service_url"),
    ("/api/v1/staff/residency-export", "stay_service_url"),
    ("/api/v1/staff/guest-profiles", "stay_service_url"),
    ("/api/v1/staff/daily-operations", "stay_service_url"),
    ("/api/v1/partner/services", "room_service_url"),
    ("/api/v1/staff/services", "room_service_url"),
    ("/api/v1/staff", "auth_service_url"),
    ("/api/v1/hotels", "room_service_url"),
    ("/api/v1/room-types", "room_service_url"),
    ("/api/v1/physical-rooms", "room_service_url"),
    ("/api/v1/rate-plans", "room_service_url"),
    ("/api/v1/search", "room_service_url"),
    ("/api/v1/bookings", "reservation_service_url"),
    ("/api/v1/payments", "payment_service_url"),
    ("/api/v1/refunds", "payment_service_url"),
    ("/api/v1/vat-invoices", "payment_service_url"),
    ("/api/v1/reports", "payment_service_url"),
    ("/api/v1/stays", "stay_service_url"),
    ("/api/v1/notifications", "notification_service_url"),
]


def resolve_upstream(path: str) -> str | None:
    for prefix, attr in ROUTE_PREFIXES:
        if path == prefix or path.startswith(f"{prefix}/"):
            return getattr(settings, attr).rstrip("/")
    return None


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": settings.app_name}


@app.api_route(
    "/api/v1/{path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
)
async def proxy_api(path: str, request: Request) -> Response:
    full_path = f"/api/v1/{path}"

    if full_path == "/api/v1/internal" or full_path.startswith("/api/v1/internal/"):
        raise HTTPException(
            status_code=403,
            detail="Internal endpoints are not exposed through gateway",
        )

    client_ip = request.client.host if request.client else "unknown"
    allowed, remaining = check_rate_limit(client_ip)
    if not allowed:
        raise HTTPException(status_code=429, detail="Rate limit exceeded")

    upstream_base = resolve_upstream(full_path)
    if not upstream_base:
        raise HTTPException(status_code=404, detail="Unknown API route")

    target_url = f"{upstream_base}{full_path}"
    forward_headers = {
        key: value
        for key, value in request.headers.items()
        if key.lower() not in HOP_BY_HOP_HEADERS
    }
    forward_headers.setdefault("x-forwarded-for", client_ip)

    body = await request.body()
    query_params = list(request.query_params.multi_items())

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            upstream_resp = await client.request(
                method=request.method,
                url=target_url,
                headers=forward_headers,
                params=query_params,
                content=body,
            )
    except httpx.RequestError as exc:
        raise HTTPException(status_code=502, detail=f"Upstream service unavailable: {exc}")

    response_headers = {
        key: value
        for key, value in upstream_resp.headers.items()
        if key.lower() not in HOP_BY_HOP_HEADERS
    }
    response_headers["X-RateLimit-Remaining"] = str(remaining)

    return Response(
        content=upstream_resp.content,
        status_code=upstream_resp.status_code,
        headers=response_headers,
        media_type=upstream_resp.headers.get("content-type"),
    )
