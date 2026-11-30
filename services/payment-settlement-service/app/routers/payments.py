import uuid

from fastapi import APIRouter, Depends, Header
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Payment
from app.schemas import (
    PaymentInitRequest,
    PaymentInitResponse,
    PaymentResponse,
    PaymentWebhookRequest,
    RevenueReportResponse,
)
from app.security import AuthUser, get_current_user, require_roles
from app.services import (
    get_revenue_report,
    handle_payment_webhook,
    init_payment,
    list_booking_payments,
)

router = APIRouter(tags=["payments"])
partner_or_admin_dep = require_roles("HOTEL_PARTNER", "ADMIN")


@router.post("/api/v1/payments/init", response_model=PaymentInitResponse)
def init_payment_endpoint(
    payload: PaymentInitRequest,
    actor: AuthUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaymentInitResponse:
    return init_payment(db, actor, payload)


@router.post("/api/v1/payments/webhook", response_model=PaymentResponse)
def webhook_endpoint(
    payload: PaymentWebhookRequest,
    x_webhook_signature: str | None = Header(default=None, alias="X-Webhook-Signature"),
    db: Session = Depends(get_db),
) -> Payment:
    return handle_payment_webhook(db, payload, x_webhook_signature)


@router.get("/api/v1/payments/booking/{booking_id}", response_model=list[PaymentResponse])
def list_booking_payments_endpoint(
    booking_id: uuid.UUID,
    actor: AuthUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Payment]:
    return list_booking_payments(db, booking_id, actor)


@router.get("/api/v1/reports/hotels/{hotel_id}/revenue", response_model=RevenueReportResponse)
def revenue_report_endpoint(
    hotel_id: uuid.UUID,
    actor: AuthUser = Depends(partner_or_admin_dep),
    db: Session = Depends(get_db),
) -> RevenueReportResponse:
    return get_revenue_report(db, hotel_id, actor)
