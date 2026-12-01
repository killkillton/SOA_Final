from contextlib import asynccontextmanager
import logging
import threading

from fastapi import Depends, FastAPI, HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal, get_db
from app.mq import start_consumer, stop_consumer
from app.redis_client import redis_client
from app.routers import bookings, internal
from app.services import process_overdue_no_shows

logger = logging.getLogger("reservation-booking-service.scheduler")
_scheduler_stop = threading.Event()
_scheduler_thread: threading.Thread | None = None


def _no_show_loop() -> None:
    while not _scheduler_stop.wait(timeout=max(30, settings.no_show_check_interval_seconds)):
        db = SessionLocal()
        try:
            process_overdue_no_shows(db)
        except Exception:
            logger.warning("Error in periodic no-show cutoff loop", exc_info=True)
        finally:
            db.close()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global _scheduler_thread
    if settings.enable_mq_consumer:
        start_consumer()
        if settings.enable_no_show_scheduler:
            _scheduler_stop.clear()
            _scheduler_thread = threading.Thread(target=_no_show_loop, name="no-show-scheduler", daemon=True)
            _scheduler_thread.start()
    try:
        yield
    finally:
        _scheduler_stop.set()
        stop_consumer()


app = FastAPI(title="Reservation & Booking Service", version="0.1.0", lifespan=lifespan)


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


app.include_router(bookings.router)
app.include_router(internal.router)
