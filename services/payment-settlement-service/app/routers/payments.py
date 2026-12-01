import uuid

from fastapi import APIRouter, Depends, Header, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Payment, Refund
from app.schemas import (
    PaymentInitRequest,
    PaymentInitResponse,
    PaymentOtpRequest,
    PaymentOtpResponse,
    PaymentResponse,
    PaymentWebhookRequest,
    RefundResponse,
    RevenueReportResponse,
    VnpayCreateUrlRequest,
    VnpayCreateUrlResponse,
    VnpayReturnResponse,
)
from app.security import AuthUser, get_current_user, require_roles
from app.services import (
    create_vnpay_payment_url,
    get_revenue_report,
    handle_payment_webhook,
    handle_vnpay_ipn,
    handle_vnpay_return,
    init_payment,
    list_booking_payments,
    list_booking_refunds,
    request_payment_otp,
)

router = APIRouter(tags=["payments"])
partner_or_admin_dep = require_roles("HOTEL_PARTNER", "ADMIN")


@router.post("/api/v1/payments/otp", response_model=PaymentOtpResponse)
def payment_otp_endpoint(
    payload: PaymentOtpRequest,
    actor: AuthUser = Depends(get_current_user),
) -> PaymentOtpResponse:
    return request_payment_otp(actor, payload)


@router.post("/api/v1/payments/init", response_model=PaymentInitResponse)
def init_payment_endpoint(
    payload: PaymentInitRequest,
    actor: AuthUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaymentInitResponse:
    return init_payment(db, actor, payload)


@router.post("/api/v1/payments/vnpay/create-payment-url", response_model=VnpayCreateUrlResponse)
def vnpay_create_payment_url_endpoint(
    payload: VnpayCreateUrlRequest,
    request: Request,
    actor: AuthUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> VnpayCreateUrlResponse:
    client_ip = request.headers.get("x-forwarded-for") or (request.client.host if request.client else "127.0.0.1")
    return create_vnpay_payment_url(db, actor, payload, client_ip=client_ip)


@router.get("/api/v1/payments/vnpay/return", response_model=VnpayReturnResponse)
def vnpay_return_endpoint(
    request: Request,
    db: Session = Depends(get_db),
) -> VnpayReturnResponse:
    return handle_vnpay_return(db, dict(request.query_params))


@router.get("/api/v1/payments/vnpay/ipn")
def vnpay_ipn_endpoint(
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, str]:
    return handle_vnpay_ipn(db, dict(request.query_params))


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


@router.get("/api/v1/refunds/booking/{booking_id}", response_model=list[RefundResponse])
def list_booking_refunds_endpoint(
    booking_id: uuid.UUID,
    actor: AuthUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Refund]:
    return list_booking_refunds(db, booking_id, actor)


@router.get("/api/v1/reports/hotels/{hotel_id}/revenue", response_model=RevenueReportResponse)
def revenue_report_endpoint(
    hotel_id: uuid.UUID,
    actor: AuthUser = Depends(partner_or_admin_dep),
    db: Session = Depends(get_db),
) -> RevenueReportResponse:
    return get_revenue_report(db, hotel_id, actor)
