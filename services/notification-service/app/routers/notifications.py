import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import NotificationLog
from app.schemas import NotificationLogResponse, SendNotificationRequest
from app.security import AuthUser, get_current_user, verify_internal_api_key
from app.services import list_notifications, process_email_message

router = APIRouter(tags=["notifications"])


@router.get("/api/v1/notifications", response_model=list[NotificationLogResponse])
def get_notifications(
    user_id: uuid.UUID | None = None,
    actor: AuthUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[NotificationLog]:
    target_user_id = user_id if actor.role == "ADMIN" else actor.user_id
    return list_notifications(db, target_user_id)


@router.post(
    "/api/v1/internal/notifications/send",
    response_model=NotificationLogResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(verify_internal_api_key)],
)
def send_internal_notification(
    payload: SendNotificationRequest,
    db: Session = Depends(get_db),
) -> NotificationLog:
    return process_email_message(db, payload)
