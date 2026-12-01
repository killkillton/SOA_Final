import json
import logging
import threading
import time
import uuid

import pika

from app.config import settings
from app.database import SessionLocal

logger = logging.getLogger("checkin-stay-service.mq")
_stop_event = threading.Event()
_consumer_thread: threading.Thread | None = None


def publish_email_event(
    user_id: uuid.UUID,
    email_type: str,
    recipient_email: str,
    subject: str,
    body: str,
) -> None:
    try:
        connection = pika.BlockingConnection(pika.URLParameters(settings.rabbitmq_url))
        try:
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
            payload = json.dumps(
                {
                    "user_id": str(user_id),
                    "type": email_type,
                    "recipient_email": recipient_email,
                    "subject": subject,
                    "body": body,
                }
            )
            channel.basic_publish(
                exchange="",
                routing_key="notification.email.queue",
                body=payload.encode("utf-8"),
                properties=pika.BasicProperties(delivery_mode=2),
            )
        finally:
            connection.close()
    except Exception:
        logger.warning("Could not publish voucher email for %s", recipient_email, exc_info=True)


def _handle_payment_succeeded(ch, method, _properties, body: bytes) -> None:
    from app.services import create_stay_for_booking

    try:
        data = json.loads(body.decode("utf-8"))
        booking_id = uuid.UUID(data["booking_id"])
        hotel_id = uuid.UUID(data["hotel_id"])
        items = data.get("items", [])
        db = SessionLocal()
        try:
            qr_codes: list[str] = []
            for item in items:
                stay = create_stay_for_booking(
                    db=db,
                    booking_id=booking_id,
                    booking_item_id=uuid.UUID(item["item_id"]),
                    hotel_id=hotel_id,
                )
                if stay.voucher_qr_code:
                    qr_codes.append(stay.voucher_qr_code)

            recipient = data.get("recipient_email")
            user_id = data.get("user_id")
            if recipient and user_id and qr_codes:
                publish_email_event(
                    user_id=uuid.UUID(user_id),
                    email_type="VOUCHER",
                    recipient_email=recipient,
                    subject=f"Hotel Check-in QR Voucher - {data.get('booking_code', booking_id)}",
                    body=f"Present QR voucher code(s) at check-in: {', '.join(qr_codes)}",
                )
        finally:
            db.close()
        ch.basic_ack(delivery_tag=method.delivery_tag)
    except Exception:
        logger.exception("Error processing payment.succeeded in checkin-stay-service")
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)


def _handle_booking_event(ch, method, _properties, body: bytes) -> None:
    from app.services import invalidate_stays_for_booking

    try:
        data = json.loads(body.decode("utf-8"))
        booking_id = uuid.UUID(data["booking_id"])
        reason_status = str(data.get("reason_status", "CANCELLED"))
        db = SessionLocal()
        try:
            invalidate_stays_for_booking(db, booking_id, reason_status=reason_status)
        finally:
            db.close()
        ch.basic_ack(delivery_tag=method.delivery_tag)
    except Exception:
        logger.warning("Could not invalidate stay from booking event", exc_info=True)
        ch.basic_ack(delivery_tag=method.delivery_tag)


def _consume_loop() -> None:
    while not _stop_event.is_set():
        connection = None
        try:
            connection = pika.BlockingConnection(pika.URLParameters(settings.rabbitmq_url))
            channel = connection.channel()
            channel.exchange_declare(exchange="payment.succeeded", exchange_type="topic", durable=True)
            channel.queue_declare(queue="stay.payment_succeeded.queue", durable=True)
            channel.queue_bind(
                queue="stay.payment_succeeded.queue",
                exchange="payment.succeeded",
                routing_key="#",
            )
            channel.exchange_declare(exchange="booking.events", exchange_type="topic", durable=True)
            channel.queue_declare(queue="stay.booking_events.queue", durable=True)
            channel.queue_bind(
                queue="stay.booking_events.queue",
                exchange="booking.events",
                routing_key="booking.cancelled",
            )
            channel.queue_bind(
                queue="stay.booking_events.queue",
                exchange="booking.events",
                routing_key="booking.no_show",
            )
            channel.basic_qos(prefetch_count=10)
            channel.basic_consume(
                queue="stay.payment_succeeded.queue",
                on_message_callback=_handle_payment_succeeded,
            )
            channel.basic_consume(
                queue="stay.booking_events.queue",
                on_message_callback=_handle_booking_event,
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
    _consumer_thread = threading.Thread(target=_consume_loop, name="stay-mq-consumer", daemon=True)
    _consumer_thread.start()


def stop_consumer() -> None:
    _stop_event.set()
