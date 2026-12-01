import json
import logging
import threading
import time
import uuid

import pika

from app.config import settings
from app.database import SessionLocal

logger = logging.getLogger("reservation-booking-service.mq")
_stop_event = threading.Event()
_consumer_thread: threading.Thread | None = None


def _declare_topology(channel) -> None:
    channel.exchange_declare(exchange="booking.dlx", exchange_type="direct", durable=True)
    channel.queue_declare(queue="booking.expired", durable=True)
    channel.queue_bind(queue="booking.expired", exchange="booking.dlx", routing_key="booking.expired")
    channel.queue_declare(
        queue="booking.delay_15m",
        durable=True,
        arguments={
            "x-message-ttl": settings.hold_ttl_minutes * 60 * 1000,
            "x-dead-letter-exchange": "booking.dlx",
            "x-dead-letter-routing-key": "booking.expired",
        },
    )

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


def publish_booking_delay_15m(booking_id: uuid.UUID, hold_ids: list[str]) -> None:
    try:
        connection = pika.BlockingConnection(pika.URLParameters(settings.rabbitmq_url))
        try:
            channel = connection.channel()
            _declare_topology(channel)
            payload = json.dumps({"booking_id": str(booking_id), "hold_ids": hold_ids})
            channel.basic_publish(
                exchange="",
                routing_key="booking.delay_15m",
                body=payload.encode("utf-8"),
                properties=pika.BasicProperties(delivery_mode=2),
            )
        finally:
            connection.close()
    except Exception:
        logger.warning("Could not publish booking.delay_15m for %s", booking_id, exc_info=True)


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
            _declare_topology(channel)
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
        logger.warning("Could not publish email event for %s", recipient_email, exc_info=True)


def publish_booking_event(routing_key: str, payload_dict: dict) -> None:
    try:
        connection = pika.BlockingConnection(pika.URLParameters(settings.rabbitmq_url))
        try:
            channel = connection.channel()
            channel.exchange_declare(exchange="booking.events", exchange_type="topic", durable=True)
            channel.basic_publish(
                exchange="booking.events",
                routing_key=routing_key,
                body=json.dumps(payload_dict).encode("utf-8"),
                properties=pika.BasicProperties(delivery_mode=2),
            )
        finally:
            connection.close()
    except Exception:
        logger.warning("Could not publish booking event %s", routing_key, exc_info=True)


def _handle_booking_expired(ch, method, _properties, body: bytes) -> None:
    from app.services import expire_booking_if_pending

    try:
        data = json.loads(body.decode("utf-8"))
        booking_id = uuid.UUID(data["booking_id"])
        db = SessionLocal()
        try:
            expire_booking_if_pending(db, booking_id)
        finally:
            db.close()
        ch.basic_ack(delivery_tag=method.delivery_tag)
    except Exception:
        logger.exception("Error processing booking.expired")
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)


def _handle_payment_succeeded(ch, method, _properties, body: bytes) -> None:
    from app.services import apply_payment_succeeded

    try:
        data = json.loads(body.decode("utf-8"))
        booking_id = uuid.UUID(data["booking_id"])
        paid_amount = int(data["amount"])
        raw_pid = data.get("payment_id")
        payment_id = uuid.UUID(raw_pid) if raw_pid else None
        db = SessionLocal()
        try:
            apply_payment_succeeded(db, booking_id, paid_amount, payment_id=payment_id)
        finally:
            db.close()
        ch.basic_ack(delivery_tag=method.delivery_tag)
    except Exception:
        logger.exception("Error processing payment.succeeded")
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)


def _consume_loop() -> None:
    while not _stop_event.is_set():
        connection = None
        try:
            connection = pika.BlockingConnection(pika.URLParameters(settings.rabbitmq_url))
            channel = connection.channel()
            _declare_topology(channel)

            channel.exchange_declare(exchange="payment.succeeded", exchange_type="topic", durable=True)
            channel.queue_declare(queue="reservation.payment_succeeded.queue", durable=True)
            channel.queue_bind(
                queue="reservation.payment_succeeded.queue",
                exchange="payment.succeeded",
                routing_key="#",
            )

            channel.basic_qos(prefetch_count=10)
            channel.basic_consume(queue="booking.expired", on_message_callback=_handle_booking_expired)
            channel.basic_consume(
                queue="reservation.payment_succeeded.queue",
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
    _consumer_thread = threading.Thread(target=_consume_loop, name="booking-mq-consumer", daemon=True)
    _consumer_thread.start()


def stop_consumer() -> None:
    _stop_event.set()
