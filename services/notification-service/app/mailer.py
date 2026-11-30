import logging
import smtplib
from email.message import EmailMessage

from app.config import settings

logger = logging.getLogger("notification-service")


def send_email(recipient_email: str, subject: str, body: str) -> None:
    if not settings.smtp_user or not settings.smtp_password:
        logger.info("[DEV MAIL] to=%s subject=%r body=%s", recipient_email, subject, body)
        return

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = settings.smtp_from_email or settings.smtp_user
    msg["To"] = recipient_email
    msg.set_content(body)

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as server:
        server.starttls()
        server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(msg)
