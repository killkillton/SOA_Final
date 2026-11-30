import json
import logging
import threading
import time
import uuid

import pika

from app.config import settings
from app.database import SessionLocal
from app.models import NotificationStatus, NotificationType
from app.schemas import SendNotificationRequest
from app.services import process_email_message

logger = logging.getLogger("notification-service.mq")
_stop_event = threading.Event()
_consumer_thread: threading.Thread | None = None


def _handle_email_delivery(ch, method, _properties, body: bytes) -> None:
    try:
        data = json.loads(body.decode("utf-8"))
        req = SendNotificationRequest(
            user_id=uuid.UUID(data["user_id"]),
            type=NotificationType(data["type"]),
            recipient_email=data["recipient_email"],
            subject=data["subject"],
            body=data["body"],
        )
    except Exception:
        logger.exception("Invalid email queue payload; rejecting to DLQ")
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
        return

    db = SessionLocal()
    try:
        log = process_email_message(db, req)
        if log.status == NotificationStatus.SENT:
            ch.basic_ack(delivery_tag=method.delivery_tag)
        else:
            ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
    finally:
        db.close()


def _handle_payment_succeeded(ch, method, _properties, body: bytes) -> None:
    try:
        data = json.loads(body.decode("utf-8"))
        recipient_email = data.get("recipient_email")
        user_id = data.get("user_id")
        if recipient_email and user_id:
            req = SendNotificationRequest(
                user_id=uuid.UUID(user_id),
                type=NotificationType.RECEIPT,
                recipient_email=recipient_email,
                subject=f"Payment Receipt - Booking {data.get('booking_code', data.get('booking_id'))}",
                body=(
                    f"Payment {data.get('payment_id')} of {data.get('amount')} VND "
                    f"for booking {data.get('booking_id')} succeeded."
                ),
            )
            db = SessionLocal()
            try:
                process_email_message(db, req)
            finally:
                db.close()
        ch.basic_ack(delivery_tag=method.delivery_tag)
    except Exception:
        logger.exception("Failed handling payment.succeeded event")
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)


def _consume_loop() -> None:
    while not _stop_event.is_set():
        connection = None
        try:
            params = pika.URLParameters(settings.rabbitmq_url)
            connection = pika.BlockingConnection(params)
            channel = connection.channel()

            channel.exchange_declare(exchange="notification.email.dlx", exchange_type="direct", durable=True)
            channel.queue_declare(queue="notification.email.dlq", durable=True)
            channel.queue_bind(
                queue="notification.email.dlq",
                exchange="notification.email.dlx",
                routing_key="notification.email.queue",
            )
            channel.queue_declare(
                queue="notification.email.queue",
                durable=True,
                arguments={
                    "x-dead-letter-exchange": "notification.email.dlx",
                    "x-dead-letter-routing-key": "notification.email.queue",
                },
            )

            channel.exchange_declare(exchange="payment.succeeded", exchange_type="topic", durable=True)
            channel.queue_declare(queue="notification.payment_succeeded.queue", durable=True)
            channel.queue_bind(
                queue="notification.payment_succeeded.queue",
                exchange="payment.succeeded",
                routing_key="#",
            )

            channel.basic_qos(prefetch_count=10)
            channel.basic_consume(queue="notification.email.queue", on_message_callback=_handle_email_delivery)
            channel.basic_consume(
                queue="notification.payment_succeeded.queue",
                on_message_callback=_handle_payment_succeeded,
            )

            while not _stop_event.is_set():
                connection.process_data_events(time_limit=1.0)
        except Exception:
            logger.warning("RabbitMQ consumer reconnecting in 3s", exc_info=True)
            time.sleep(3)
        finally:
            if connection is not None and connection.is_open:
                try:
                    connection.close()
                except Exception:
                    pass


def start_consumer() -> None:
    global _consumer_thread
    if _consumer_thread is not None and _consumer_thread.is_alive():
        return
    _stop_event.clear()
    _consumer_thread = threading.Thread(target=_consume_loop, name="notif-mq-consumer", daemon=True)
    _consumer_thread.start()


def stop_consumer() -> None:
    _stop_event.set()
