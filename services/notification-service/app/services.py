import logging
import time
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.mailer import send_email
from app.models import NotificationLog, NotificationStatus
from app.schemas import SendNotificationRequest

logger = logging.getLogger("notification-service")


def process_email_message(db: Session, payload: SendNotificationRequest) -> NotificationLog:
    sent = False
    attempts = max(1, settings.max_retries)
    for attempt in range(attempts):
        try:
            send_email(payload.recipient_email, payload.subject, payload.body)
            sent = True
            break
        except Exception as exc:
            logger.warning(
                "Email delivery attempt %d/%d failed for %s: %s",
                attempt + 1,
                attempts,
                payload.recipient_email,
                exc,
            )
            if attempt + 1 < attempts:
                time.sleep(2**attempt)
            continue

    log = NotificationLog(
        user_id=payload.user_id,
        type=payload.type,
        recipient_email=payload.recipient_email,
        status=NotificationStatus.SENT if sent else NotificationStatus.FAILED,
        sent_at=datetime.now(timezone.utc) if sent else None,
    )
    db.add(log)
    db.commit()
    db.refresh(log)
    return log


def list_notifications(db: Session, user_id: uuid.UUID | None) -> list[NotificationLog]:
    stmt = select(NotificationLog)
    if user_id is not None:
        stmt = stmt.where(NotificationLog.user_id == user_id)
    return list(db.scalars(stmt.order_by(NotificationLog.created_at.desc())))
