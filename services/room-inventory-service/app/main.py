from fastapi import Depends, FastAPI, HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.redis_client import redis_client
from app.routers import hotel_services, hotels, internal, rooms, search

app = FastAPI(title="Room, Inventory & Pricing Service", version="0.1.0")


@app.get("/health", tags=["health"])
def health(db: Session = Depends(get_db)) -> dict[str, str]:
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database unavailable",
        ) from exc

    try:
        redis_client.ping()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Redis unavailable",
        ) from exc

    return {
        "status": "ok",
        "service": settings.service_name,
        "database": "connected",
        "redis": "connected",
    }


app.include_router(hotels.router)
app.include_router(hotel_services.router)
app.include_router(rooms.router)
app.include_router(search.router)
app.include_router(internal.router)
