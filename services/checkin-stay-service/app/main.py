from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.mq import start_consumer, stop_consumer
from app.routers import internal, staff_ops, stays


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if settings.enable_mq_consumer:
        start_consumer()
    try:
        yield
    finally:
        stop_consumer()


app = FastAPI(title="Check-in, Stay & Folio Service", version="0.1.0", lifespan=lifespan)


@app.get("/health", tags=["health"])
def health(db: Session = Depends(get_db)) -> dict[str, str]:
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database unavailable",
        ) from exc
    return {"status": "ok", "service": settings.service_name, "database": "connected"}


app.include_router(stays.router)
app.include_router(staff_ops.router)
app.include_router(internal.router)
