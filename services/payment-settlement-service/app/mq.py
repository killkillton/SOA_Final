import json
import logging
import uuid

import pika

from app.config import settings

logger = logging.getLogger("payment-settlement-service.mq")


def publish_payment_succeeded(payload: dict) -> None:
    try:
        connection = pika.BlockingConnection(pika.URLParameters(settings.rabbitmq_url))
        try:
            channel = connection.channel()
            channel.exchange_declare(exchange="payment.succeeded", exchange_type="topic", durable=True)
            channel.basic_publish(
                exchange="payment.succeeded",
                routing_key="payment.succeeded",
                body=json.dumps(payload).encode("utf-8"),
                properties=pika.BasicProperties(delivery_mode=2),
            )
        finally:
            connection.close()
    except Exception:
        logger.warning("Could not publish payment.succeeded event", exc_info=True)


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
        logger.warning("Could not publish email event for %s", recipient_email, exc_info=True)
