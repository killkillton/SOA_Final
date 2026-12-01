import logging
import re
import smtplib
from email.message import EmailMessage

from app.config import settings

logger = logging.getLogger("notification-service")


def resolve_delivery_recipient(recipient_email: str) -> str:
    """Route synthetic demo domains to a single Gmail inbox using +tag aliases."""
    base = settings.smtp_plus_alias_email.strip()
    if not base or "@" not in base or "@" not in recipient_email:
        return recipient_email

    local_part, domain = recipient_email.strip().lower().rsplit("@", 1)
    alias_domains = {
        d.strip().lower() for d in settings.smtp_alias_domains.split(",") if d.strip()
    }
    if domain not in alias_domains:
        return recipient_email

    tag = re.sub(r"[^a-z0-9._-]", "-", local_part).strip("-") or "user"
    base_local, base_domain = base.rsplit("@", 1)
    base_local = base_local.split("+", 1)[0]
    return f"{base_local}+{tag}@{base_domain}"


def send_email(recipient_email: str, subject: str, body: str) -> None:
    delivery_to = resolve_delivery_recipient(recipient_email)
    if not settings.smtp_user or not settings.smtp_password:
        logger.info(
            "[DEV MAIL] to=%s original=%s subject=%r body=%s",
            delivery_to,
            recipient_email,
            subject,
            body,
        )
        return

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = settings.smtp_from_email or settings.smtp_user
    msg["To"] = delivery_to
    if delivery_to != recipient_email:
        msg["X-Original-Recipient"] = recipient_email
    msg.set_content(body)

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
        server.ehlo()
        server.starttls()
        server.ehlo()
        server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(msg)
    logger.info(
        "[SMTP SENT] to=%s original=%s subject=%r",
        delivery_to,
        recipient_email,
        subject,
    )
