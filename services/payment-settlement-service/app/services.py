import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import (
    confirm_hold,
    get_booking,
    get_hotel,
    get_user_internal,
    mark_booking_overpaid_conflict,
    mark_booking_paid,
    try_rehold_room,
)
from app.config import settings
from app.models import (
    Payment,
    PaymentGateway,
    PaymentStage,
    PaymentStatus,
    PayoutBatch,
    PayoutStatus,
    Refund,
    RefundStatus,
    VatInvoice,
    VatInvoiceStatus,
    VatIssuerType,
)
from app.mq import publish_email_event, publish_payment_succeeded
from app.redis_client import generate_and_store_otp, verify_otp
from app.schemas import (
    DisputeUpdateRequest,
    InternalExtraChargePaymentRequest,
    InternalRefundRequest,
    PaymentInitRequest,
    PaymentInitResponse,
    PaymentWebhookRequest,
    PayoutOtpRequest,
    PayoutOtpResponse,
    PayoutSettleRequest,
    RevenueReportResponse,
    VatIssueRequest,
    VatRegisterRequest,
)
from app.security import AuthUser


def _round_vnd(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def compute_webhook_signature(payment_id: uuid.UUID, gateway_txn_id: str, amount: int, status_str: str) -> str:
    msg = f"{payment_id}:{gateway_txn_id}:{amount}:{status_str}".encode("utf-8")
    return hmac.new(settings.webhook_secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def verify_webhook_signature(
    payload: PaymentWebhookRequest,
    signature: str | None,
) -> None:
    if not signature:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing webhook signature")
    expected = compute_webhook_signature(
        payload.payment_id,
        payload.gateway_txn_id,
        payload.amount,
        payload.status,
    )
    if not secrets.compare_digest(expected, signature):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid webhook signature")


def init_payment(db: Session, actor: AuthUser, payload: PaymentInitRequest) -> PaymentInitResponse:
    booking = get_booking(payload.booking_id)
    if actor.role == "CUSTOMER" and booking.get("customer_id") != str(actor.user_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this booking")

    if booking["status"] not in ("PENDING_PAYMENT", "PARTIALLY_PAID", "CONFIRMED"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot initialize payment for booking in status {booking['status']}",
        )

    hotel_id = uuid.UUID(booking["hotel_id"])
    hotel = get_hotel(hotel_id)
    is_walkin = booking.get("source") == "WALK_IN"
    commission_rate = Decimal("0.0000") if is_walkin else Decimal(str(hotel["commission_rate"]))

    total_amount = int(booking["total_amount"])
    paid_amount = int(booking["paid_amount"])
    remaining = max(0, total_amount - paid_amount)

    if payload.payment_stage == PaymentStage.FULL:
        amount = remaining
        if amount <= 0:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Booking is already fully paid")
    elif payload.payment_stage == PaymentStage.DEPOSIT:
        if payload.amount is None:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="amount is required for DEPOSIT")
        amount = payload.amount
        if amount > remaining:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Deposit exceeds remaining balance")
        min_commission = _round_vnd(Decimal(total_amount) * commission_rate)
        if not is_walkin and amount <= min_commission:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Deposit must exceed platform commission ({min_commission} VND)",
            )
    elif payload.payment_stage == PaymentStage.BALANCE:
        amount = payload.amount if payload.amount is not None else remaining
        if amount <= 0 or amount > remaining:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid balance amount")
    else:
        if payload.amount is None:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="amount is required")
        amount = payload.amount

    if payload.payment_stage in (PaymentStage.FULL, PaymentStage.DEPOSIT) and not is_walkin:
        commission_amount = _round_vnd(Decimal(total_amount) * commission_rate)
        commission_amount = min(commission_amount, amount)
        hotel_payout_amount = amount - commission_amount
    else:
        # Balance and extra stay charges collected at front desk incur 0% platform commission.
        commission_rate = Decimal("0.0000")
        commission_amount = 0
        hotel_payout_amount = amount

    is_cash = payload.gateway == PaymentGateway.CASH
    if is_cash and actor.role == "CUSTOMER":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only hotel staff can record CASH payments")

    now = datetime.now(timezone.utc)
    payment = Payment(
        booking_id=payload.booking_id,
        hotel_id=hotel_id,
        payment_stage=payload.payment_stage,
        gateway=payload.gateway,
        gateway_txn_id=f"CASH-{uuid.uuid4().hex[:12]}" if is_cash else None,
        amount=amount,
        commission_rate_snapshot=commission_rate,
        commission_amount=commission_amount,
        hotel_payout_amount=hotel_payout_amount,
        status=PaymentStatus.PAID if is_cash else PaymentStatus.PENDING,
        paid_at=now if is_cash else None,
    )
    db.add(payment)
    db.commit()
    db.refresh(payment)

    if is_cash:
        mark_booking_paid(payment.booking_id, payment.amount, payment.payment_id)

    mock_txn_id = f"{payload.gateway.value}-{payment.payment_id.hex[:10]}"
    sig = compute_webhook_signature(payment.payment_id, mock_txn_id, payment.amount, "SUCCESS")
    payment_url = None if is_cash else f"https://sandbox.gateway.local/pay/{payment.payment_id}?txn={mock_txn_id}"
    return PaymentInitResponse(
        payment_id=payment.payment_id,
        booking_id=payment.booking_id,
        amount=payment.amount,
        commission_amount=payment.commission_amount,
        hotel_payout_amount=payment.hotel_payout_amount,
        gateway=payment.gateway,
        status=payment.status,
        payment_url=payment_url,
        dev_webhook_signature=sig,
    )


def handle_payment_webhook(
    db: Session,
    payload: PaymentWebhookRequest,
    signature: str | None,
) -> Payment:
    verify_webhook_signature(payload, signature)

    existing_by_txn = db.scalar(select(Payment).where(Payment.gateway_txn_id == payload.gateway_txn_id))
    if existing_by_txn is not None:
        return existing_by_txn

    payment = db.scalar(select(Payment).where(Payment.payment_id == payload.payment_id))
    if payment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found")
    if payment.amount != payload.amount:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Webhook amount mismatch")
    if payment.status != PaymentStatus.PENDING:
        return payment
    if payload.status.upper() != "SUCCESS":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Payment was not successful")

    booking = get_booking(payment.booking_id)
    now = datetime.now(timezone.utc)

    if booking["status"] == "EXPIRED":
        reheld_ids: list[str] = []
        rehold_ok = True
        for item in booking.get("items", []):
            hold = try_rehold_room(
                booking_id=payment.booking_id,
                room_type_id=item["room_type_id"],
                check_in_date=booking["check_in_date"],
                check_out_date=booking["check_out_date"],
                rooms_count=int(item["rooms_count"]),
            )
            if hold is None:
                rehold_ok = False
                break
            reheld_ids.append(hold["hold_id"])

        if not rehold_ok:
            payment.gateway_txn_id = payload.gateway_txn_id
            payment.status = PaymentStatus.REFUNDED
            payment.paid_at = now
            db.add(
                Refund(
                    payment_id=payment.payment_id,
                    booking_id=payment.booking_id,
                    refund_amount=payment.amount,
                    reason="Auto-refund: late webhook arrived after expiry and rooms sold out",
                    status=RefundStatus.COMPLETED,
                    refunded_at=now,
                )
            )
            db.commit()
            db.refresh(payment)
            mark_booking_overpaid_conflict(payment.booking_id)

            recipient = booking.get("primary_guest_email")
            cust_id = booking.get("customer_id")
            if recipient and cust_id:
                publish_email_event(
                    user_id=uuid.UUID(cust_id),
                    email_type="REFUND",
                    recipient_email=recipient,
                    subject=f"Auto-Refund Initiated - {booking.get('booking_code')}",
                    body=(
                        f"Your late payment of {payment.amount} VND arrived after booking expiration "
                        f"and the room sold out. A full refund has been automatically issued."
                    ),
                )
            return payment

        for hid in reheld_ids:
            confirm_hold(hid)

        payment.gateway_txn_id = payload.gateway_txn_id
        payment.status = PaymentStatus.PAID
        payment.paid_at = now
        db.commit()
        db.refresh(payment)
        mark_booking_paid(payment.booking_id, payment.amount, payment.payment_id, allow_expired_recovery=True)
    else:
        payment.gateway_txn_id = payload.gateway_txn_id
        payment.status = PaymentStatus.PAID
        payment.paid_at = now
        db.commit()
        db.refresh(payment)
        mark_booking_paid(payment.booking_id, payment.amount, payment.payment_id)

    event_payload = {
        "payment_id": str(payment.payment_id),
        "booking_id": str(payment.booking_id),
        "booking_code": booking.get("booking_code"),
        "hotel_id": str(payment.hotel_id),
        "amount": payment.amount,
        "user_id": booking.get("customer_id"),
        "recipient_email": booking.get("primary_guest_email"),
        "items": booking.get("items", []),
    }
    publish_payment_succeeded(event_payload)
    return payment


def create_extra_charge_payment(db: Session, payload: InternalExtraChargePaymentRequest) -> Payment:
    now = datetime.now(timezone.utc)
    payment = Payment(
        booking_id=payload.booking_id,
        hotel_id=payload.hotel_id,
        payment_stage=PaymentStage.EXTRA_CHARGE,
        gateway=payload.gateway,
        gateway_txn_id=f"EXTRA-{uuid.uuid4().hex[:12]}",
        amount=payload.amount,
        commission_rate_snapshot=Decimal("0.0000"),
        commission_amount=0,
        hotel_payout_amount=payload.amount,
        status=PaymentStatus.PAID,
        paid_at=now,
    )
    db.add(payment)
    db.commit()
    db.refresh(payment)
    return payment


def create_refund_record(db: Session, payload: InternalRefundRequest) -> Refund:
    payment = db.scalar(
        select(Payment)
        .where(Payment.booking_id == payload.booking_id, Payment.status == PaymentStatus.PAID)
        .order_by(Payment.created_at.desc())
    )
    if payment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Paid payment not found for booking")

    now = datetime.now(timezone.utc)
    refund = Refund(
        payment_id=payment.payment_id,
        booking_id=payload.booking_id,
        refund_amount=payload.refund_amount,
        reason=payload.reason,
        status=RefundStatus.COMPLETED,
        refunded_at=now,
    )
    if payload.refund_amount >= payment.amount:
        payment.status = PaymentStatus.REFUNDED
    db.add(refund)
    db.commit()
    db.refresh(refund)
    return refund


def list_booking_payments(db: Session, booking_id: uuid.UUID, actor: AuthUser) -> list[Payment]:
    booking = get_booking(booking_id)
    if actor.role == "CUSTOMER" and booking.get("customer_id") != str(actor.user_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this booking")
    if actor.role in ("HOTEL_PARTNER", "HOTEL_STAFF") and actor.hotel_id is not None:
        if str(actor.hotel_id) != booking["hotel_id"]:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this hotel")
    return list(db.scalars(select(Payment).where(Payment.booking_id == booking_id).order_by(Payment.created_at.asc())))


def register_vat_invoice(db: Session, actor: AuthUser, payload: VatRegisterRequest) -> VatInvoice:
    booking = get_booking(payload.booking_id)
    if actor.role == "CUSTOMER" and booking.get("customer_id") != str(actor.user_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this booking")

    existing = db.scalar(
        select(VatInvoice).where(
            VatInvoice.booking_id == payload.booking_id,
            VatInvoice.issuer_type == VatIssuerType.HOTEL_TO_CUSTOMER,
        )
    )
    if existing is not None:
        existing.buyer_name = payload.buyer_name
        existing.buyer_tax_code = payload.buyer_tax_code
        existing.buyer_address = payload.buyer_address
        existing.receiver_email = str(payload.receiver_email)
        db.commit()
        db.refresh(existing)
        return existing

    subtotal = int(booking["room_subtotal"]) + int(booking["service_charge"])
    vat_amount = int(booking["vat_amount"])
    total_amount = int(booking["total_amount"])
    invoice = VatInvoice(
        issuer_type=VatIssuerType.HOTEL_TO_CUSTOMER,
        booking_id=payload.booking_id,
        buyer_name=payload.buyer_name,
        buyer_tax_code=payload.buyer_tax_code,
        buyer_address=payload.buyer_address,
        receiver_email=str(payload.receiver_email),
        subtotal_amount=subtotal,
        vat_amount=vat_amount,
        total_amount=total_amount,
        status=VatInvoiceStatus.REGISTERED,
    )
    db.add(invoice)
    db.commit()
    db.refresh(invoice)
    return invoice


def issue_vat_invoice(
    db: Session,
    invoice_id: uuid.UUID,
    actor: AuthUser,
    payload: VatIssueRequest,
) -> VatInvoice:
    invoice = db.scalar(select(VatInvoice).where(VatInvoice.invoice_id == invoice_id))
    if invoice is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="VAT invoice not found")
    if invoice.status == VatInvoiceStatus.ISSUED:
        return invoice
    if invoice.booking_id is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="VAT invoice has no booking_id")

    booking = get_booking(invoice.booking_id)
    if actor.role in ("HOTEL_PARTNER", "HOTEL_STAFF") and actor.hotel_id is not None:
        if str(actor.hotel_id) != booking["hotel_id"]:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this hotel")

    # BR-12: Hotel-to-customer VAT invoice cannot be issued before stay Check-out completes.
    if booking["status"] != "COMPLETED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="VAT invoice can only be issued after check-out (booking COMPLETED)",
        )

    invoice.subtotal_amount += payload.extra_subtotal
    invoice.vat_amount += payload.extra_vat_amount
    invoice.total_amount = invoice.subtotal_amount + invoice.vat_amount
    invoice.status = VatInvoiceStatus.ISSUED
    invoice.issued_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(invoice)

    publish_email_event(
        user_id=actor.user_id,
        email_type="VAT_INVOICE",
        recipient_email=invoice.receiver_email,
        subject=f"Official VAT Invoice Issued - {booking.get('booking_code')}",
        body=f"VAT Invoice {invoice.invoice_id} issued for {invoice.buyer_name}: {invoice.total_amount} VND.",
    )
    return invoice


def toggle_payment_dispute(
    db: Session,
    payment_id: uuid.UUID,
    payload: DisputeUpdateRequest,
) -> Payment:
    payment = db.scalar(select(Payment).where(Payment.payment_id == payment_id))
    if payment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found")
    if payment.payout_id is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Payment already settled in a payout batch")
    payment.is_disputed = payload.is_disputed
    db.commit()
    db.refresh(payment)
    return payment


def request_payout_otp(actor: AuthUser, payload: PayoutOtpRequest) -> PayoutOtpResponse:
    code = generate_and_store_otp("PAYOUT", actor.user_id, payload.hotel_id)
    publish_email_event(
        user_id=actor.user_id,
        email_type="OTP",
        recipient_email=actor.email,
        subject=f"Partner Payout Approval OTP - Hotel {payload.hotel_id}",
        body=f"Your Admin payout settlement OTP is {code}. Valid for {settings.otp_ttl_seconds} seconds.",
    )
    return PayoutOtpResponse(
        hotel_id=payload.hotel_id,
        expires_in_seconds=settings.otp_ttl_seconds,
        dev_otp_code=code,
    )


def settle_partner_payout(db: Session, actor: AuthUser, payload: PayoutSettleRequest) -> PayoutBatch:
    if payload.period_end < payload.period_start:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid payout date range")

    verify_otp("PAYOUT", actor.user_id, payload.hotel_id, payload.otp_code)

    start_dt = datetime.combine(payload.period_start, time.min, tzinfo=timezone.utc)
    end_dt = datetime.combine(payload.period_end + timedelta(days=1), time.min, tzinfo=timezone.utc)

    payments = list(
        db.scalars(
            select(Payment).where(
                Payment.hotel_id == payload.hotel_id,
                Payment.status == PaymentStatus.PAID,
                Payment.payout_id.is_(None),
                Payment.is_disputed.is_(False),
                Payment.paid_at >= start_dt,
                Payment.paid_at < end_dt,
            )
        )
    )
    if not payments:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="No eligible payments to settle in period")

    total_gross = sum(p.amount for p in payments)
    total_commission = sum(p.commission_amount for p in payments)
    net_payout = sum(p.hotel_payout_amount for p in payments)
    now = datetime.now(timezone.utc)

    batch = PayoutBatch(
        hotel_id=payload.hotel_id,
        period_start=payload.period_start,
        period_end=payload.period_end,
        total_gross_amount=total_gross,
        total_commission=total_commission,
        net_payout_amount=net_payout,
        status=PayoutStatus.SETTLED,
        settled_at=now,
    )
    db.add(batch)
    db.flush()

    for p in payments:
        p.payout_id = batch.payout_id

    hotel = get_hotel(payload.hotel_id)
    partner_user = get_user_internal(uuid.UUID(hotel["partner_user_id"]))
    partner_email = partner_user["email"] if partner_user else actor.email

    if total_commission > 0:
        comm_vat = _round_vnd(Decimal(total_commission) * settings.vat_rate)
        db.add(
            VatInvoice(
                issuer_type=VatIssuerType.PLATFORM_TO_HOTEL,
                payout_id=batch.payout_id,
                buyer_name=hotel["name"],
                buyer_tax_code=hotel["tax_code"],
                buyer_address=hotel.get("address") or hotel["city"],
                receiver_email=partner_email,
                subtotal_amount=total_commission,
                vat_amount=comm_vat,
                total_amount=total_commission + comm_vat,
                status=VatInvoiceStatus.ISSUED,
                issued_at=now,
            )
        )

    db.commit()
    db.refresh(batch)

    publish_email_event(
        user_id=uuid.UUID(hotel["partner_user_id"]),
        email_type="PAYOUT",
        recipient_email=partner_email,
        subject=f"Partner Payout Settled - {hotel['name']}",
        body=(
            f"Payout {batch.payout_id} settled for {payload.period_start} to {payload.period_end}. "
            f"Gross: {total_gross} VND, Commission: {total_commission} VND, Net Payout: {net_payout} VND."
        ),
    )
    return batch


def get_revenue_report(db: Session, hotel_id: uuid.UUID, actor: AuthUser) -> RevenueReportResponse:
    hotel = get_hotel(hotel_id)
    if actor.role == "HOTEL_PARTNER" and hotel["partner_user_id"] != str(actor.user_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this hotel")

    payments = list(
        db.scalars(select(Payment).where(Payment.hotel_id == hotel_id, Payment.status == PaymentStatus.PAID))
    )
    return RevenueReportResponse(
        hotel_id=hotel_id,
        total_gross_amount=sum(p.amount for p in payments),
        total_commission=sum(p.commission_amount for p in payments),
        net_hotel_payout=sum(p.hotel_payout_amount for p in payments),
        unsettled_amount=sum(p.hotel_payout_amount for p in payments if p.payout_id is None and not p.is_disputed),
        settled_amount=sum(p.hotel_payout_amount for p in payments if p.payout_id is not None),
        disputed_amount=sum(p.hotel_payout_amount for p in payments if p.is_disputed),
    )
