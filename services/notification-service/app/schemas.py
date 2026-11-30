import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models import NotificationStatus, NotificationType


class SendNotificationRequest(BaseModel):
    user_id: uuid.UUID
    type: NotificationType
    recipient_email: str = Field(min_length=3, max_length=255)
    subject: str = Field(min_length=1, max_length=255)
    body: str = Field(min_length=1)


class NotificationLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    notif_id: uuid.UUID
    user_id: uuid.UUID
    type: NotificationType
    recipient_email: str
    status: NotificationStatus
    sent_at: datetime | None
    created_at: datetime
