import logging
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
    release_hold,
    try_rehold_room,
)
from app.config import settings
from app.gateway_adapter import (
    VN_TZ,
    build_vnpay_payment_url,
    compute_webhook_signature as adapter_compute_webhook_signature,
    execute_gateway_refund,
    initiate_gateway_payment,
    verify_vnpay_signature,
)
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
    CancelSettlementRequest,
    CancelSettlementResponse,
    DisputeUpdateRequest,
    InternalExtraChargePaymentRequest,
    InternalRefundRequest,
    InternalVatRegisterRequest,
    ManualRefundCompleteRequest,
    ModifySettlementRequest,
    PaymentInitRequest,
    PaymentInitResponse,
    PaymentOtpRequest,
    PaymentOtpResponse,
    PaymentWebhookRequest,
    PayoutConfirmTransferRequest,
    PayoutOtpRequest,
    PayoutOtpResponse,
    PayoutSettleRequest,
    RevenueReportResponse,
    VatIssueRequest,
    VatRegisterRequest,
    VnpayCreateUrlRequest,
    VnpayCreateUrlResponse,
    VnpayReturnResponse,
)
from app.security import AuthUser

ONLINE_GATEWAYS = (PaymentGateway.VNPAY, PaymentGateway.MOMO)
ONLINE_STAGES = (PaymentStage.FULL, PaymentStage.DEPOSIT, PaymentStage.BALANCE)


def _round_vnd(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def compute_webhook_signature(payment_id: uuid.UUID, gateway_txn_id: str, amount: int, status_str: str) -> str:
    return adapter_compute_webhook_signature(settings.webhook_secret, payment_id, gateway_txn_id, amount, status_str)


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


def _assert_hotel_actor_access(actor: AuthUser, hotel_id: uuid.UUID, hotel: dict | None = None) -> dict:
    hotel_data = hotel if hotel is not None else get_hotel(hotel_id)
    if actor.role == "ADMIN":
        return hotel_data
    if actor.role == "HOTEL_PARTNER":
        if hotel_data.get("partner_user_id") == str(actor.user_id):
            return hotel_data
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this hotel")
    if actor.role == "HOTEL_STAFF":
        if actor.hotel_id is not None and str(actor.hotel_id) == str(hotel_id):
            return hotel_data
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this hotel")
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this hotel")


def _assert_booking_actor_access(actor: AuthUser, booking: dict) -> None:
    if actor.role == "ADMIN":
        return
    if actor.role == "CUSTOMER":
        if booking.get("customer_id") == str(actor.user_id):
            return
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this booking")
    if actor.role in ("HOTEL_PARTNER", "HOTEL_STAFF"):
        _assert_hotel_actor_access(actor, uuid.UUID(booking["hotel_id"]))
        return
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this booking")


def request_payment_otp(actor: AuthUser, payload: PaymentOtpRequest) -> PaymentOtpResponse:
    booking = get_booking(payload.booking_id)
    _assert_booking_actor_access(actor, booking)
    code = generate_and_store_otp("PAYMENT", actor.user_id, payload.booking_id)
    recipient = actor.email or booking.get("primary_guest_email")
    if recipient:
        publish_email_event(
            user_id=actor.user_id,
            email_type="OTP",
            recipient_email=recipient,
            subject=f"Payment Verification OTP - {booking.get('booking_code', payload.booking_id)}",
            body=f"Your payment verification OTP is {code}. Valid for {settings.otp_ttl_seconds} seconds.",
        )
    return PaymentOtpResponse(
        booking_id=payload.booking_id,
        expires_in_seconds=settings.otp_ttl_seconds,
        dev_otp_code=code,
    )


def _completed_refund_map(db: Session, payment_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not payment_ids:
        return {}
    refunds = list(
        db.scalars(
            select(Refund).where(
                Refund.payment_id.in_(payment_ids),
                Refund.status == RefundStatus.COMPLETED,
            )
        )
    )
    totals: dict[uuid.UUID, int] = {}
    for r in refunds:
        totals[r.payment_id] = totals.get(r.payment_id, 0) + int(r.refund_amount)
    return totals


logger = logging.getLogger(__name__)


def _safe_publish_refund_email(db: Session, refund: Refund) -> None:
    try:
        booking = get_booking(refund.booking_id)
        if booking.get("primary_guest_email") and booking.get("customer_id"):
            publish_email_event(
                user_id=uuid.UUID(booking["customer_id"]),
                email_type="REFUND",
                recipient_email=booking["primary_guest_email"],
                subject=f"Refund Completed - {booking.get('booking_code')}",
                body=(
                    f"Your refund of {int(refund.refund_amount)} VND (Ref: {refund.gateway_refund_id}) "
                    f"has been completed."
                ),
            )
    except Exception as exc:
        logger.warning("Non-blocking failure publishing refund email for refund %s: %s", refund.refund_id, exc)


def _execute_refund_with_retry(
    db: Session,
    payment: Payment,
    refund_amount: int,
    reason: str | None,
    actor_user_id: uuid.UUID | None = None,
    simulate_failure: bool = False,
    existing_refund: Refund | None = None,
) -> Refund:
    amount_vnd = int(refund_amount)
    if amount_vnd <= 0:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="refund_amount must be positive")

    if existing_refund is not None and existing_refund.status == RefundStatus.COMPLETED:
        return existing_refund

    already_refunded = _completed_refund_map(db, [payment.payment_id]).get(payment.payment_id, 0)
    if already_refunded + amount_vnd > int(payment.amount):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Refund amount ({amount_vnd} VND) exceeds remaining refundable balance "
                f"({max(0, int(payment.amount) - already_refunded)} VND)"
            ),
        )

    if existing_refund is None:
        refund = Refund(
            payment_id=payment.payment_id,
            booking_id=payment.booking_id,
            gateway=payment.gateway,
            refund_amount=amount_vnd,
            reason=reason,
            status=RefundStatus.PROCESSING,
            retry_count=0,
            processed_by_user_id=actor_user_id,
        )
        db.add(refund)
        db.flush()
    else:
        refund = existing_refund
        refund.status = RefundStatus.PROCESSING
        if actor_user_id is not None:
            refund.processed_by_user_id = actor_user_id

    max_attempts = max(1, settings.refund_max_retries)
    last_error: str | None = None
    succeeded = False
    gateway_refund_id: str | None = None

    for _ in range(max_attempts):
        refund.retry_count += 1
        result = execute_gateway_refund(payment, refund, settings, simulate_failure=simulate_failure)
        if result.success:
            succeeded = True
            gateway_refund_id = result.gateway_refund_id
            last_error = None
            break
        last_error = result.error_message or "Payment gateway refund failed"

    now = datetime.now(timezone.utc)
    if succeeded:
        refund.status = RefundStatus.COMPLETED
        refund.gateway_refund_id = gateway_refund_id
        refund.last_error = None
        refund.refunded_at = now
        db.flush()

        refunded_total = _completed_refund_map(db, [payment.payment_id]).get(payment.payment_id, 0)
        if refunded_total >= int(payment.amount):
            payment.status = PaymentStatus.REFUNDED
    else:
        refund.status = RefundStatus.FAILED
        refund.last_error = last_error

    db.commit()
    db.refresh(refund)
    return refund


def init_payment(db: Session, actor: AuthUser, payload: PaymentInitRequest) -> PaymentInitResponse:
    booking = get_booking(payload.booking_id)
    _assert_booking_actor_access(actor, booking)

    if booking["status"] not in ("PENDING_PAYMENT", "PARTIALLY_PAID", "CONFIRMED"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot initialize payment for booking in status {booking['status']}",
        )

    is_cash = payload.gateway == PaymentGateway.CASH
    if is_cash and actor.role == "CUSTOMER":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only hotel staff can record CASH payments")

    if settings.require_payment_otp and not is_cash and actor.role == "CUSTOMER":
        if not payload.otp_code:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="OTP code is required before initiating online payment",
            )
        verify_otp("PAYMENT", actor.user_id, payload.booking_id, payload.otp_code)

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

    gw_res = initiate_gateway_payment(payment, booking, settings)
    return PaymentInitResponse(
        payment_id=payment.payment_id,
        booking_id=payment.booking_id,
        amount=payment.amount,
        commission_amount=payment.commission_amount,
        hotel_payout_amount=payment.hotel_payout_amount,
        gateway=payment.gateway,
        status=payment.status,
        payment_url=gw_res.payment_url,
        dev_webhook_signature=gw_res.dev_webhook_signature,
    )


def _apply_successful_payment_settlement(
    db: Session,
    payment: Payment,
    booking: dict,
    gateway_txn_id: str,
) -> Payment:
    now = datetime.now(timezone.utc)
    if booking["status"] in ("CANCELLED", "NO_SHOW", "COMPLETED", "OVERPAID_CONFLICT"):
        payment.gateway_txn_id = gateway_txn_id
        payment.paid_at = now
        payment.status = PaymentStatus.PAID
        db.commit()
        _execute_refund_with_retry(
            db,
            payment,
            payment.amount,
            f"Auto-refund: payment webhook arrived while booking in {booking['status']} status",
        )
        db.refresh(payment)
        return payment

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
            for partial_hid in reheld_ids:
                release_hold(partial_hid)

            payment.gateway_txn_id = gateway_txn_id
            payment.status = PaymentStatus.PAID
            payment.paid_at = now
            db.commit()
            _execute_refund_with_retry(
                db,
                payment,
                payment.amount,
                "Auto-refund: late webhook arrived after expiry and rooms sold out",
            )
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
                        f"and the room sold out. A full refund has been automatically initiated."
                    ),
                )
            return payment

        for hid in reheld_ids:
            confirm_hold(hid)

        payment.gateway_txn_id = gateway_txn_id
        payment.status = PaymentStatus.PAID
        payment.paid_at = now
        db.commit()
        db.refresh(payment)
        mark_booking_paid(payment.booking_id, payment.amount, payment.payment_id, allow_expired_recovery=True)
    else:
        payment.gateway_txn_id = gateway_txn_id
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
    return _apply_successful_payment_settlement(db, payment, booking, payload.gateway_txn_id)


def create_vnpay_payment_url(
    db: Session,
    actor: AuthUser,
    payload: VnpayCreateUrlRequest,
    client_ip: str | None = None,
) -> VnpayCreateUrlResponse:
    tmn_code = settings.effective_vnp_tmn_code
    hash_secret = settings.effective_vnp_hash_secret
    if not tmn_code or not hash_secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="VNPay Sandbox credentials (VNP_TMN_CODE / VNP_HASH_SECRET) are not configured",
        )

    target_booking_id = payload.booking_id or payload.order_id
    if target_booking_id is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="order_id or booking_id is required",
        )

    booking = get_booking(target_booking_id)
    _assert_booking_actor_access(actor, booking)

    if booking["status"] not in ("PENDING_PAYMENT", "PARTIALLY_PAID", "CONFIRMED"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot initialize payment for booking in status {booking['status']}",
        )

    if settings.require_payment_otp and actor.role == "CUSTOMER":
        if not payload.otp_code:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="OTP code is required before initiating online payment",
            )
        verify_otp("PAYMENT", actor.user_id, target_booking_id, payload.otp_code)

    hotel_id = uuid.UUID(booking["hotel_id"])
    hotel = get_hotel(hotel_id)
    is_walkin = booking.get("source") == "WALK_IN"
    commission_rate = Decimal("0.0000") if is_walkin else Decimal(str(hotel["commission_rate"]))

    total_amount = int(booking["total_amount"])
    paid_amount = int(booking["paid_amount"])
    remaining = max(0, total_amount - paid_amount)

    if payload.payment_stage == PaymentStage.FULL:
        amount = payload.amount if payload.amount is not None else remaining
        if amount <= 0 or amount > remaining:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Invalid full payment amount")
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
        commission_amount = min(_round_vnd(Decimal(total_amount) * commission_rate), amount)
        hotel_payout_amount = amount - commission_amount
    else:
        commission_rate = Decimal("0.0000")
        commission_amount = 0
        hotel_payout_amount = amount

    now_vn = datetime.now(VN_TZ)
    vnp_txn_ref = f"VNP{now_vn.strftime('%Y%m%d%H%M%S')}{uuid.uuid4().hex[:6].upper()}"
    payment = Payment(
        booking_id=target_booking_id,
        hotel_id=hotel_id,
        payment_stage=payload.payment_stage,
        gateway=PaymentGateway.VNPAY,
        gateway_txn_id=vnp_txn_ref,
        amount=amount,
        commission_rate_snapshot=commission_rate,
        commission_amount=commission_amount,
        hotel_payout_amount=hotel_payout_amount,
        status=PaymentStatus.PENDING,
        paid_at=None,
    )
    db.add(payment)
    db.commit()
    db.refresh(payment)

    order_info = payload.order_info or f"Thanh toan don phong {booking.get('booking_code', target_booking_id)}"
    payment_url = build_vnpay_payment_url(
        tmn_code=tmn_code,
        hash_secret=hash_secret,
        vnp_url=settings.effective_vnp_url,
        return_url=settings.effective_vnp_return_url,
        txn_ref=vnp_txn_ref,
        amount_vnd=amount,
        order_info=order_info,
        ip_addr=client_ip,
        bank_code=payload.bank_code,
        now_vn=now_vn,
    )
    return VnpayCreateUrlResponse(
        payment_id=payment.payment_id,
        booking_id=payment.booking_id,
        vnp_txn_ref=vnp_txn_ref,
        amount=payment.amount,
        status=payment.status,
        payment_url=payment_url,
    )


def _process_vnpay_callback(db: Session, query_params: dict[str, str]) -> tuple[str, VnpayReturnResponse | None]:
    hash_secret = settings.effective_vnp_hash_secret
    if not verify_vnpay_signature(query_params, hash_secret):
        return "97", None

    txn_ref = str(query_params.get("vnp_TxnRef") or "").strip()
    if not txn_ref:
        return "01", None

    payment = db.scalar(select(Payment).where(Payment.gateway_txn_id == txn_ref))
    if payment is None:
        return "01", None

    raw_amount = str(query_params.get("vnp_Amount") or "0").strip()
    try:
        vnp_amount = int(raw_amount)
    except ValueError:
        return "04", None
    if vnp_amount != payment.amount * 100:
        return "04", None

    resp_code = str(query_params.get("vnp_ResponseCode") or "").strip()
    txn_status = str(query_params.get("vnp_TransactionStatus") or resp_code).strip()
    vnp_txn_no = str(query_params.get("vnp_TransactionNo") or "").strip() or None

    # Idempotency: do not re-process already settled or already failed transactions.
    if payment.status == PaymentStatus.PAID:
        return "02", VnpayReturnResponse(
            verified=True,
            status="SUCCESS",
            payment_status=payment.status,
            payment_id=payment.payment_id,
            booking_id=payment.booking_id,
            vnp_txn_ref=txn_ref,
            vnp_transaction_no=vnp_txn_no,
            vnp_response_code=resp_code,
            vnp_transaction_status=txn_status,
            amount=payment.amount,
            already_processed=True,
            message="Transaction already confirmed",
        )

    if payment.status == PaymentStatus.FAILED:
        return "02", VnpayReturnResponse(
            verified=True,
            status="FAILED",
            payment_status=payment.status,
            payment_id=payment.payment_id,
            booking_id=payment.booking_id,
            vnp_txn_ref=txn_ref,
            vnp_transaction_no=vnp_txn_no,
            vnp_response_code=resp_code,
            vnp_transaction_status=txn_status,
            amount=payment.amount,
            already_processed=True,
            message="Transaction already marked failed",
        )

    if resp_code == "00" and txn_status == "00":
        booking = get_booking(payment.booking_id)
        updated = _apply_successful_payment_settlement(db, payment, booking, txn_ref)
        return "00", VnpayReturnResponse(
            verified=True,
            status="SUCCESS",
            payment_status=updated.status,
            payment_id=updated.payment_id,
            booking_id=updated.booking_id,
            vnp_txn_ref=txn_ref,
            vnp_transaction_no=vnp_txn_no,
            vnp_response_code=resp_code,
            vnp_transaction_status=txn_status,
            amount=updated.amount,
            already_processed=False,
            message="VNPay payment succeeded",
        )

    payment.status = PaymentStatus.FAILED
    db.commit()
    db.refresh(payment)
    return "00", VnpayReturnResponse(
        verified=True,
        status="FAILED",
        payment_status=payment.status,
        payment_id=payment.payment_id,
        booking_id=payment.booking_id,
        vnp_txn_ref=txn_ref,
        vnp_transaction_no=vnp_txn_no,
        vnp_response_code=resp_code,
        vnp_transaction_status=txn_status,
        amount=payment.amount,
        already_processed=False,
        message=f"VNPay payment failed (code={resp_code}, status={txn_status})",
    )


def handle_vnpay_return(db: Session, query_params: dict[str, str]) -> VnpayReturnResponse:
    rsp_code, result = _process_vnpay_callback(db, query_params)
    if rsp_code == "97":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid VNPay checksum")
    if rsp_code == "01":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="VNPay transaction not found")
    if rsp_code == "04":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="VNPay amount mismatch")
    assert result is not None
    return result


def handle_vnpay_ipn(db: Session, query_params: dict[str, str]) -> dict[str, str]:
    rsp_code, _ = _process_vnpay_callback(db, query_params)
    messages = {
        "00": "Confirm Success",
        "01": "Order not found",
        "02": "Order already confirmed",
        "04": "Invalid amount",
        "97": "Invalid checksum",
    }
    return {"RspCode": rsp_code, "Message": messages.get(rsp_code, "Unknown error")}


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

    return _execute_refund_with_retry(
        db,
        payment,
        payload.refund_amount,
        payload.reason,
        simulate_failure=payload.simulate_gateway_failure,
    )


def _rebalance_online_payment_splits(
    payments: list[Payment],
    retained_amount: int,
) -> tuple[int, int]:
    online_paid = [
        p
        for p in payments
        if p.gateway in ONLINE_GATEWAYS
        and p.payment_stage in ONLINE_STAGES
        and p.status == PaymentStatus.PAID
    ]
    if not online_paid:
        return 0, 0

    if retained_amount <= 0:
        for p in online_paid:
            p.commission_amount = 0
            p.hotel_payout_amount = 0
        return 0, 0

    primary = online_paid[0]
    rate = Decimal(str(primary.commission_rate_snapshot))
    new_commission = min(_round_vnd(Decimal(retained_amount) * rate), retained_amount)
    new_hotel_payout = retained_amount - new_commission

    primary.commission_amount = new_commission
    primary.hotel_payout_amount = new_hotel_payout
    for secondary in online_paid[1:]:
        secondary.commission_amount = 0
        secondary.hotel_payout_amount = 0
    return new_commission, new_hotel_payout


def process_cancellation_settlement(
    db: Session,
    booking_id: uuid.UUID,
    payload: CancelSettlementRequest,
) -> CancelSettlementResponse:
    vat_invoices = list(
        db.scalars(
            select(VatInvoice).where(
                VatInvoice.booking_id == booking_id,
                VatInvoice.issuer_type == VatIssuerType.HOTEL_TO_CUSTOMER,
                VatInvoice.status == VatInvoiceStatus.REGISTERED,
            )
        )
    )
    voided_ids: list[uuid.UUID] = []
    for inv in vat_invoices:
        inv.status = VatInvoiceStatus.VOID
        voided_ids.append(inv.invoice_id)
        logger.info("Voided VAT invoice %s for cancelled booking %s (REGISTERED -> VOID)", inv.invoice_id, booking_id)

    all_settled_payments = list(
        db.scalars(
            select(Payment)
            .where(
                Payment.booking_id == booking_id,
                Payment.status.in_((PaymentStatus.PAID, PaymentStatus.REFUNDED)),
            )
            .order_by(Payment.created_at.asc())
        )
    )
    existing_refunds = list(
        db.scalars(
            select(Refund)
            .where(Refund.booking_id == booking_id)
            .order_by(Refund.created_at.desc())
        )
    )

    existing_completed = next((r for r in existing_refunds if r.status == RefundStatus.COMPLETED), None)
    if existing_completed is not None:
        if voided_ids:
            db.commit()
        adj_comm = sum(int(p.commission_amount) for p in all_settled_payments if p.gateway in ONLINE_GATEWAYS)
        adj_payout = sum(int(p.hotel_payout_amount) for p in all_settled_payments if p.gateway in ONLINE_GATEWAYS)
        return CancelSettlementResponse(
            booking_id=booking_id,
            refund_id=existing_completed.refund_id,
            refund_status=existing_completed.status,
            refund_amount=int(existing_completed.refund_amount),
            adjusted_commission_amount=adj_comm,
            adjusted_hotel_payout_amount=adj_payout,
            voided_vat_invoice_ids=voided_ids,
        )

    req_refund = int(payload.refund_amount)
    total_paid = sum(int(p.amount) for p in all_settled_payments)
    total_completed_refunds = sum(int(r.refund_amount) for r in existing_refunds if r.status == RefundStatus.COMPLETED)
    if req_refund > 0 and total_completed_refunds + req_refund > total_paid:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Refund amount ({req_refund} VND) exceeds total paid amount ({total_paid - total_completed_refunds} VND)",
        )

    paid_payments = [p for p in all_settled_payments if p.status == PaymentStatus.PAID]
    adj_comm, adj_payout = _rebalance_online_payment_splits(paid_payments, int(payload.retained_penalty_amount))
    db.commit()

    refund_obj: Refund | None = None
    if req_refund > 0 and paid_payments:
        existing_failed = next(
            (r for r in existing_refunds if r.status == RefundStatus.FAILED and int(r.refund_amount) == req_refund),
            None,
        )
        if existing_failed is not None:
            target_payment = next(
                (p for p in paid_payments if p.payment_id == existing_failed.payment_id),
                paid_payments[-1],
            )
            refund_obj = _execute_refund_with_retry(
                db,
                target_payment,
                req_refund,
                existing_failed.reason or payload.reason or "Booking cancellation refund",
                simulate_failure=payload.simulate_gateway_failure,
                existing_refund=existing_failed,
            )
        else:
            completed_by_payment = _completed_refund_map(db, [p.payment_id for p in paid_payments])
            target_payment = next(
                (
                    p
                    for p in reversed(paid_payments)
                    if p.gateway in ONLINE_GATEWAYS and int(p.amount) - completed_by_payment.get(p.payment_id, 0) >= req_refund
                ),
                next(
                    (p for p in reversed(paid_payments) if p.gateway in ONLINE_GATEWAYS),
                    paid_payments[-1],
                ),
            )
            refund_obj = _execute_refund_with_retry(
                db,
                target_payment,
                req_refund,
                payload.reason or "Booking cancellation refund",
                simulate_failure=payload.simulate_gateway_failure,
            )

    return CancelSettlementResponse(
        booking_id=booking_id,
        refund_id=refund_obj.refund_id if refund_obj else None,
        refund_status=refund_obj.status if refund_obj else None,
        refund_amount=int(refund_obj.refund_amount) if refund_obj else 0,
        adjusted_commission_amount=adj_comm,
        adjusted_hotel_payout_amount=adj_payout,
        voided_vat_invoice_ids=voided_ids,
    )


def process_modification_settlement(
    db: Session,
    booking_id: uuid.UUID,
    payload: ModifySettlementRequest,
) -> CancelSettlementResponse:
    vat_invoices = list(
        db.scalars(
            select(VatInvoice).where(
                VatInvoice.booking_id == booking_id,
                VatInvoice.status == VatInvoiceStatus.REGISTERED,
            )
        )
    )
    for inv in vat_invoices:
        inv.subtotal_amount = payload.new_room_subtotal + payload.new_service_charge
        inv.vat_amount = payload.new_vat_amount
        inv.total_amount = payload.new_total_amount

    payments = list(
        db.scalars(
            select(Payment)
            .where(Payment.booking_id == booking_id, Payment.status == PaymentStatus.PAID)
            .order_by(Payment.created_at.asc())
        )
    )
    refund_obj: Refund | None = None
    if payload.refund_amount > 0 and payments:
        target_payment = next(
            (p for p in reversed(payments) if p.gateway in ONLINE_GATEWAYS),
            payments[-1],
        )
        retained = max(0, sum(p.amount for p in payments if p.gateway in ONLINE_GATEWAYS) - payload.refund_amount)
        adj_comm, adj_payout = _rebalance_online_payment_splits(payments, retained)
        db.commit()
        refund_obj = _execute_refund_with_retry(
            db,
            target_payment,
            payload.refund_amount,
            payload.reason or "Booking modification price difference refund",
            simulate_failure=payload.simulate_gateway_failure,
        )
    else:
        adj_comm = sum(p.commission_amount for p in payments if p.gateway in ONLINE_GATEWAYS)
        adj_payout = sum(p.hotel_payout_amount for p in payments if p.gateway in ONLINE_GATEWAYS)
        db.commit()

    return CancelSettlementResponse(
        booking_id=booking_id,
        refund_id=refund_obj.refund_id if refund_obj else None,
        refund_status=refund_obj.status if refund_obj else None,
        refund_amount=refund_obj.refund_amount if refund_obj else 0,
        adjusted_commission_amount=adj_comm,
        adjusted_hotel_payout_amount=adj_payout,
        voided_vat_invoice_ids=[],
    )


def list_booking_payments(db: Session, booking_id: uuid.UUID, actor: AuthUser) -> list[Payment]:
    booking = get_booking(booking_id)
    _assert_booking_actor_access(actor, booking)
    return list(db.scalars(select(Payment).where(Payment.booking_id == booking_id).order_by(Payment.created_at.asc())))


def list_booking_refunds(db: Session, booking_id: uuid.UUID, actor: AuthUser) -> list[Refund]:
    booking = get_booking(booking_id)
    _assert_booking_actor_access(actor, booking)
    return list(db.scalars(select(Refund).where(Refund.booking_id == booking_id).order_by(Refund.created_at.desc())))


def admin_list_refunds(
    db: Session,
    status_filter: RefundStatus | None = None,
    booking_id: uuid.UUID | None = None,
) -> list[Refund]:
    stmt = select(Refund)
    if status_filter is not None:
        stmt = stmt.where(Refund.status == status_filter)
    if booking_id is not None:
        stmt = stmt.where(Refund.booking_id == booking_id)
    return list(db.scalars(stmt.order_by(Refund.created_at.desc())))


def admin_retry_refund(db: Session, refund_id: uuid.UUID, actor: AuthUser) -> Refund:
    refund = db.scalar(select(Refund).where(Refund.refund_id == refund_id))
    if refund is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Refund not found")
    if refund.status == RefundStatus.COMPLETED:
        return refund
    payment = db.scalar(select(Payment).where(Payment.payment_id == refund.payment_id))
    if payment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found")

    if refund.reason and "[SIMULATE_GATEWAY_FAIL]" in refund.reason:
        refund.reason = refund.reason.replace("[SIMULATE_GATEWAY_FAIL]", "").strip()

    retried = _execute_refund_with_retry(
        db,
        payment,
        refund.refund_amount,
        refund.reason,
        actor_user_id=actor.user_id,
        existing_refund=refund,
    )
    if retried.status == RefundStatus.COMPLETED:
        _safe_publish_refund_email(db, retried)
    return retried


def admin_manual_complete_refund(
    db: Session,
    refund_id: uuid.UUID,
    payload: ManualRefundCompleteRequest,
    actor: AuthUser,
) -> Refund:
    refund = db.scalar(select(Refund).where(Refund.refund_id == refund_id))
    if refund is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Refund not found")
    if refund.status == RefundStatus.COMPLETED:
        return refund
    payment = db.scalar(select(Payment).where(Payment.payment_id == refund.payment_id))
    if payment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found")

    now = datetime.now(timezone.utc)
    refund.status = RefundStatus.COMPLETED
    refund.gateway_refund_id = payload.gateway_refund_id
    refund.processed_by_user_id = actor.user_id
    refund.last_error = None
    refund.refunded_at = now
    if payload.note:
        refund.reason = f"{refund.reason} | Manual: {payload.note}" if refund.reason else payload.note

    db.flush()
    refunded_total = _completed_refund_map(db, [payment.payment_id]).get(payment.payment_id, 0)
    if refunded_total >= int(payment.amount):
        payment.status = PaymentStatus.REFUNDED
    db.commit()
    db.refresh(refund)

    _safe_publish_refund_email(db, refund)
    return refund


def register_vat_invoice_internal(db: Session, payload: InternalVatRegisterRequest) -> VatInvoice:
    existing = db.scalar(
        select(VatInvoice).where(
            VatInvoice.booking_id == payload.booking_id,
            VatInvoice.issuer_type == VatIssuerType.HOTEL_TO_CUSTOMER,
        )
    )
    if existing is not None:
        if existing.status in (VatInvoiceStatus.ISSUED, VatInvoiceStatus.VOID):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot modify VAT invoice in status {existing.status.value}",
            )
        existing.buyer_name = payload.buyer_name
        existing.buyer_tax_code = payload.buyer_tax_code
        existing.buyer_address = payload.buyer_address
        existing.receiver_email = str(payload.receiver_email)
        existing.subtotal_amount = payload.subtotal_amount
        existing.vat_amount = payload.vat_amount
        existing.total_amount = payload.total_amount
        existing.status = VatInvoiceStatus.REGISTERED
        db.commit()
        db.refresh(existing)
        return existing

    invoice = VatInvoice(
        issuer_type=VatIssuerType.HOTEL_TO_CUSTOMER,
        booking_id=payload.booking_id,
        buyer_name=payload.buyer_name,
        buyer_tax_code=payload.buyer_tax_code,
        buyer_address=payload.buyer_address,
        receiver_email=str(payload.receiver_email),
        subtotal_amount=payload.subtotal_amount,
        vat_amount=payload.vat_amount,
        total_amount=payload.total_amount,
        status=VatInvoiceStatus.REGISTERED,
    )
    db.add(invoice)
    db.commit()
    db.refresh(invoice)
    return invoice


def register_vat_invoice(db: Session, actor: AuthUser, payload: VatRegisterRequest) -> VatInvoice:
    booking = get_booking(payload.booking_id)
    _assert_booking_actor_access(actor, booking)
    if booking["status"] in ("CANCELLED", "EXPIRED", "NO_SHOW", "OVERPAID_CONFLICT"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot register VAT invoice for booking in status {booking['status']}",
        )

    existing = db.scalar(
        select(VatInvoice).where(
            VatInvoice.booking_id == payload.booking_id,
            VatInvoice.issuer_type == VatIssuerType.HOTEL_TO_CUSTOMER,
        )
    )
    if existing is not None:
        if existing.status in (VatInvoiceStatus.ISSUED, VatInvoiceStatus.VOID):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Cannot update VAT invoice in status {existing.status.value}",
            )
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
    if invoice.status == VatInvoiceStatus.VOID:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cannot issue a VOID VAT invoice")
    if invoice.status == VatInvoiceStatus.ISSUED:
        return invoice
    if invoice.booking_id is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="VAT invoice has no booking_id")

    booking = get_booking(invoice.booking_id)
    _assert_hotel_actor_access(actor, uuid.UUID(booking["hotel_id"]))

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

    customer_uid = uuid.UUID(booking["customer_id"]) if booking.get("customer_id") else actor.user_id
    publish_email_event(
        user_id=customer_uid,
        email_type="VAT_INVOICE",
        recipient_email=invoice.receiver_email,
        subject=f"Official VAT Invoice Issued - {booking.get('booking_code')}",
        body=f"VAT Invoice {invoice.invoice_id} issued for {invoice.buyer_name}: {invoice.total_amount} VND.",
    )
    return invoice


def list_booking_vat_invoices(db: Session, booking_id: uuid.UUID, actor: AuthUser) -> list[VatInvoice]:
    booking = get_booking(booking_id)
    _assert_booking_actor_access(actor, booking)
    return list(db.scalars(select(VatInvoice).where(VatInvoice.booking_id == booking_id)))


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


def _issue_platform_vat_and_notify(
    db: Session,
    batch: PayoutBatch,
    hotel: dict,
    actor: AuthUser,
    now: datetime,
) -> None:
    partner_user = get_user_internal(uuid.UUID(hotel["partner_user_id"]))
    partner_email = partner_user["email"] if partner_user else actor.email
    effective_vat_rate = (
        Decimal(str(hotel["vat_rate"])) if hotel.get("vat_rate") is not None else settings.vat_rate
    )

    if batch.total_commission > 0:
        comm_vat = _round_vnd(Decimal(batch.total_commission) * effective_vat_rate)
        db.add(
            VatInvoice(
                issuer_type=VatIssuerType.PLATFORM_TO_HOTEL,
                payout_id=batch.payout_id,
                buyer_name=hotel["name"],
                buyer_tax_code=hotel["tax_code"],
                buyer_address=hotel.get("address") or hotel["city"],
                receiver_email=partner_email,
                subtotal_amount=batch.total_commission,
                vat_amount=comm_vat,
                total_amount=batch.total_commission + comm_vat,
                status=VatInvoiceStatus.ISSUED,
                issued_at=now,
            )
        )

    publish_email_event(
        user_id=uuid.UUID(hotel["partner_user_id"]),
        email_type="PAYOUT",
        recipient_email=partner_email,
        subject=f"Partner Payout Settled - {hotel['name']}",
        body=(
            f"Payout {batch.payout_id} settled for {batch.period_start} to {batch.period_end}. "
            f"Gross: {batch.total_gross_amount} VND, Commission: {batch.total_commission} VND, "
            f"Net Payout: {batch.net_payout_amount} VND. Bank Ref: {batch.transfer_reference}."
        ),
    )


def settle_partner_payout(db: Session, actor: AuthUser, payload: PayoutSettleRequest) -> PayoutBatch:
    if payload.period_end < payload.period_start:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid payout date range")

    if not payload.create_as_pending:
        if not payload.otp_code:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="otp_code is required to settle payout")
        verify_otp("PAYOUT", actor.user_id, payload.hotel_id, payload.otp_code)
        if not payload.transfer_reference or not payload.transfer_reference.strip():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="transfer_reference is required as bank transfer proof",
            )

    start_dt = datetime.combine(payload.period_start, time.min, tzinfo=timezone.utc)
    end_dt = datetime.combine(payload.period_end + timedelta(days=1), time.min, tzinfo=timezone.utc)

    candidates = list(
        db.scalars(
            select(Payment).where(
                Payment.hotel_id == payload.hotel_id,
                Payment.status == PaymentStatus.PAID,
                Payment.payout_id.is_(None),
                Payment.is_disputed.is_(False),
                Payment.gateway.in_(ONLINE_GATEWAYS),
                Payment.payment_stage.in_(ONLINE_STAGES),
                Payment.paid_at >= start_dt,
                Payment.paid_at < end_dt,
            )
        )
    )

    refund_map = _completed_refund_map(db, [p.payment_id for p in candidates])
    booking_cache: dict[uuid.UUID, dict] = {}
    eligible_payments: list[tuple[Payment, int]] = []

    for p in candidates:
        if p.booking_id not in booking_cache:
            booking_cache[p.booking_id] = get_booking(p.booking_id)
        booking_status = booking_cache[p.booking_id].get("status")

        if booking_status in ("COMPLETED", "NO_SHOW"):
            is_eligible = True
        elif booking_status == "CANCELLED":
            is_eligible = (p.hotel_payout_amount > 0 or p.commission_amount > 0)
        else:
            is_eligible = False

        if not is_eligible:
            continue

        effective_gross = max(0, int(p.amount) - refund_map.get(p.payment_id, 0))
        if effective_gross <= 0:
            continue
        eligible_payments.append((p, effective_gross))

    if not eligible_payments:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="No eligible payments to settle in period")

    total_gross = sum(gross for _, gross in eligible_payments)
    total_commission = sum(p.commission_amount for p, _ in eligible_payments)
    net_payout = sum(p.hotel_payout_amount for p, _ in eligible_payments)
    now = datetime.now(timezone.utc)

    batch = PayoutBatch(
        hotel_id=payload.hotel_id,
        period_start=payload.period_start,
        period_end=payload.period_end,
        total_gross_amount=total_gross,
        total_commission=total_commission,
        net_payout_amount=net_payout,
        status=PayoutStatus.PENDING if payload.create_as_pending else PayoutStatus.SETTLED,
        transfer_reference=payload.transfer_reference.strip() if payload.transfer_reference else None,
        bank_name=payload.bank_name,
        bank_account_number=payload.bank_account_number,
        transfer_note=payload.transfer_note,
        approved_by_user_id=None if payload.create_as_pending else actor.user_id,
        settled_at=None if payload.create_as_pending else now,
    )
    db.add(batch)
    db.flush()

    for p, _ in eligible_payments:
        p.payout_id = batch.payout_id

    if not payload.create_as_pending:
        hotel = get_hotel(payload.hotel_id)
        _issue_platform_vat_and_notify(db, batch, hotel, actor, now)

    db.commit()
    db.refresh(batch)
    return batch


def confirm_payout_transfer(
    db: Session,
    payout_id: uuid.UUID,
    actor: AuthUser,
    payload: PayoutConfirmTransferRequest,
) -> PayoutBatch:
    batch = db.scalar(select(PayoutBatch).where(PayoutBatch.payout_id == payout_id))
    if batch is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payout batch not found")
    if batch.status == PayoutStatus.SETTLED:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Payout batch is already settled")

    verify_otp("PAYOUT", actor.user_id, batch.hotel_id, payload.otp_code)
    now = datetime.now(timezone.utc)

    batch.status = PayoutStatus.SETTLED
    batch.transfer_reference = payload.transfer_reference.strip()
    batch.bank_name = payload.bank_name or batch.bank_name
    batch.bank_account_number = payload.bank_account_number or batch.bank_account_number
    batch.transfer_note = payload.transfer_note or batch.transfer_note
    batch.approved_by_user_id = actor.user_id
    batch.settled_at = now

    hotel = get_hotel(batch.hotel_id)
    _issue_platform_vat_and_notify(db, batch, hotel, actor, now)

    db.commit()
    db.refresh(batch)
    return batch


def get_revenue_report(db: Session, hotel_id: uuid.UUID, actor: AuthUser) -> RevenueReportResponse:
    _assert_hotel_actor_access(actor, hotel_id)

    payments = list(
        db.scalars(select(Payment).where(Payment.hotel_id == hotel_id, Payment.status == PaymentStatus.PAID))
    )
    refund_map = _completed_refund_map(db, [p.payment_id for p in payments])
    return RevenueReportResponse(
        hotel_id=hotel_id,
        total_gross_amount=sum(max(0, p.amount - refund_map.get(p.payment_id, 0)) for p in payments),
        total_commission=sum(p.commission_amount for p in payments),
        net_hotel_payout=sum(p.hotel_payout_amount for p in payments),
        unsettled_amount=sum(p.hotel_payout_amount for p in payments if p.payout_id is None and not p.is_disputed),
        settled_amount=sum(p.hotel_payout_amount for p in payments if p.payout_id is not None),
        disputed_amount=sum(p.hotel_payout_amount for p in payments if p.is_disputed),
    )
