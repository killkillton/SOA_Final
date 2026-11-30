import secrets
import string
import uuid
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import (
    confirm_hold,
    create_hold,
    expire_hold,
    fetch_quote,
    release_hold,
    trigger_refund,
)
from app.config import settings
from app.models import Booking, BookingItem, BookingLog, BookingSource, BookingStatus
from app.mq import publish_booking_delay_15m, publish_email_event
from app.redis_client import (
    generate_and_store_otp,
    get_idempotency_booking_id,
    set_idempotency_booking_id,
    verify_otp,
)
from app.schemas import (
    BookingCancelRequest,
    BookingCreateRequest,
    BookingItemInput,
    BookingModifyRequest,
    BookingNoShowRequest,
    BookingOtpRequest,
    BookingOtpResponse,
    BookingResponse,
    InternalMarkPaidRequest,
    WalkInBookingCreateRequest,
)
from app.security import AuthUser

VN_TZ = timezone(timedelta(hours=7))

ALLOWED_BOOKING_TRANSITIONS: dict[BookingStatus, set[BookingStatus]] = {
    BookingStatus.PENDING_PAYMENT: {
        BookingStatus.CONFIRMED,
        BookingStatus.PARTIALLY_PAID,
        BookingStatus.EXPIRED,
        BookingStatus.CANCELLED,
    },
    BookingStatus.PARTIALLY_PAID: {
        BookingStatus.CONFIRMED,
        BookingStatus.CANCELLED,
        BookingStatus.COMPLETED,
        BookingStatus.NO_SHOW,
    },
    BookingStatus.CONFIRMED: {
        BookingStatus.CANCELLED,
        BookingStatus.COMPLETED,
        BookingStatus.NO_SHOW,
    },
    BookingStatus.EXPIRED: {BookingStatus.OVERPAID_CONFLICT},
    BookingStatus.CANCELLED: set(),
    BookingStatus.COMPLETED: set(),
    BookingStatus.NO_SHOW: set(),
    BookingStatus.OVERPAID_CONFLICT: set(),
}


def _round_vnd(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _generate_booking_code() -> str:
    alphabet = string.ascii_uppercase + string.digits
    suffix = "".join(secrets.choice(alphabet) for _ in range(8))
    return f"BK-{suffix}"


def _build_booking_response(db: Session, booking: Booking) -> BookingResponse:
    items = list(db.scalars(select(BookingItem).where(BookingItem.booking_id == booking.booking_id)))
    logs = list(
        db.scalars(
            select(BookingLog)
            .where(BookingLog.booking_id == booking.booking_id)
            .order_by(BookingLog.created_at.asc())
        )
    )
    resp = BookingResponse.model_validate(booking)
    resp.items = items
    resp.logs = logs
    return resp


def _assert_transition(old: BookingStatus, new: BookingStatus) -> None:
    if old == new:
        return
    if new not in ALLOWED_BOOKING_TRANSITIONS[old]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Invalid booking transition from {old.value} to {new.value}",
        )


def _get_booking_or_404(db: Session, booking_id: uuid.UUID) -> Booking:
    booking = db.scalar(select(Booking).where(Booking.booking_id == booking_id))
    if booking is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Booking not found")
    return booking


def _ensure_booking_access(booking: Booking, actor: AuthUser) -> None:
    if actor.role == "ADMIN":
        return
    if actor.role in ("HOTEL_PARTNER", "HOTEL_STAFF"):
        if actor.hotel_id is None or actor.hotel_id == booking.hotel_id:
            return
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this hotel")
    if booking.customer_id != actor.user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this booking")


def _quote_and_hold_items(
    booking_id: uuid.UUID,
    hotel_id: uuid.UUID,
    check_in_date,
    check_out_date,
    items: list[BookingItemInput],
) -> tuple[list[dict], list[str], int, int, int, int]:
    quotes: list[dict] = []
    for item in items:
        q = fetch_quote(
            hotel_id=hotel_id,
            room_type_id=item.room_type_id,
            rate_plan_id=item.rate_plan_id,
            check_in_date=check_in_date,
            check_out_date=check_out_date,
            rooms_count=item.rooms_count,
            num_adults=item.num_adults,
            num_children=item.num_children,
        )
        quotes.append(q)

    hold_ids: list[str] = []
    try:
        for idx, item in enumerate(items):
            hold = create_hold(
                booking_id=booking_id,
                room_type_id=item.room_type_id,
                check_in_date=check_in_date,
                check_out_date=check_out_date,
                rooms_count=item.rooms_count,
            )
            hold_id = hold["hold_id"]
            hold_ids.append(hold_id)
            quotes[idx]["policy_snapshot_json"]["hold_id"] = hold_id
            quotes[idx]["policy_snapshot_json"]["commission_rate"] = str(quotes[idx]["commission_rate"])
    except Exception:
        for hid in hold_ids:
            release_hold(hid)
        raise

    room_subtotal = sum(int(q["price"]["room_subtotal"]) for q in quotes)
    service_charge = sum(int(q["price"]["service_charge"]) for q in quotes)
    vat_amount = sum(int(q["price"]["vat_amount"]) for q in quotes)
    total_amount = sum(int(q["price"]["total_amount"]) for q in quotes)
    return quotes, hold_ids, room_subtotal, service_charge, vat_amount, total_amount


def create_booking(
    db: Session,
    actor: AuthUser,
    payload: BookingCreateRequest,
    header_idempotency_key: str | None,
) -> BookingResponse:
    idem_key = (header_idempotency_key or payload.idempotency_key or "").strip()
    if not idem_key:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Idempotency-Key header or idempotency_key field is required",
        )

    cached_booking_id = get_idempotency_booking_id(idem_key)
    if cached_booking_id is not None:
        existing = db.scalar(select(Booking).where(Booking.booking_id == cached_booking_id))
        if existing is not None:
            return _build_booking_response(db, existing)

    existing_db = db.scalar(select(Booking).where(Booking.idempotency_key == idem_key))
    if existing_db is not None:
        set_idempotency_booking_id(idem_key, existing_db.booking_id)
        return _build_booking_response(db, existing_db)

    booking_id = uuid.uuid4()
    quotes, hold_ids, room_subtotal, service_charge, vat_amount, total_amount = _quote_and_hold_items(
        booking_id=booking_id,
        hotel_id=payload.hotel_id,
        check_in_date=payload.check_in_date,
        check_out_date=payload.check_out_date,
        items=payload.items,
    )

    try:
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=settings.hold_ttl_minutes)
        booking = Booking(
            booking_id=booking_id,
            booking_code=_generate_booking_code(),
            idempotency_key=idem_key,
            source=BookingSource.ONLINE,
            customer_id=actor.user_id,
            hotel_id=payload.hotel_id,
            primary_guest_name=payload.primary_guest_name,
            primary_guest_phone=payload.primary_guest_phone,
            primary_guest_email=str(payload.primary_guest_email) if payload.primary_guest_email else None,
            check_in_date=payload.check_in_date,
            check_out_date=payload.check_out_date,
            room_subtotal=room_subtotal,
            service_charge=service_charge,
            vat_amount=vat_amount,
            total_amount=total_amount,
            paid_amount=0,
            special_requests=payload.special_requests,
            require_vat_invoice=payload.require_vat_invoice,
            status=BookingStatus.PENDING_PAYMENT,
            expires_at=expires_at,
        )
        db.add(booking)
        db.flush()

        for item, quote in zip(payload.items, quotes, strict=True):
            db.add(
                BookingItem(
                    booking_id=booking.booking_id,
                    room_type_id=item.room_type_id,
                    rate_plan_id=item.rate_plan_id,
                    rooms_count=item.rooms_count,
                    num_adults=item.num_adults,
                    num_children=item.num_children,
                    unit_price_snapshot=int(quote["unit_price_snapshot"]),
                    policy_snapshot_json=quote["policy_snapshot_json"],
                    subtotal=int(quote["price"]["total_amount"]),
                )
            )

        db.add(
            BookingLog(
                booking_id=booking.booking_id,
                old_status=None,
                new_status=BookingStatus.PENDING_PAYMENT,
                reason="Online booking created with 15m hold",
                changed_by_user_id=actor.user_id,
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        for hid in hold_ids:
            release_hold(hid)
        raise

    set_idempotency_booking_id(idem_key, booking.booking_id)
    publish_booking_delay_15m(booking.booking_id, hold_ids)
    db.refresh(booking)
    return _build_booking_response(db, booking)


def create_walkin_booking(
    db: Session,
    actor: AuthUser,
    payload: WalkInBookingCreateRequest,
) -> BookingResponse:
    hotel_id = actor.hotel_id if actor.hotel_id is not None else payload.hotel_id
    if hotel_id is None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="hotel_id is required")
    if actor.role != "ADMIN" and actor.hotel_id is not None and payload.hotel_id and payload.hotel_id != actor.hotel_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot create walk-in for another hotel")

    booking_id = uuid.uuid4()
    quotes, hold_ids, room_subtotal, service_charge, vat_amount, total_amount = _quote_and_hold_items(
        booking_id=booking_id,
        hotel_id=hotel_id,
        check_in_date=payload.check_in_date,
        check_out_date=payload.check_out_date,
        items=payload.items,
    )

    try:
        for hid in hold_ids:
            confirm_hold(hid)

        booking = Booking(
            booking_id=booking_id,
            booking_code=_generate_booking_code(),
            idempotency_key=f"walkin-{booking_id}",
            source=BookingSource.WALK_IN,
            customer_id=None,
            hotel_id=hotel_id,
            primary_guest_name=payload.primary_guest_name,
            primary_guest_phone=payload.primary_guest_phone,
            primary_guest_email=str(payload.primary_guest_email) if payload.primary_guest_email else None,
            check_in_date=payload.check_in_date,
            check_out_date=payload.check_out_date,
            room_subtotal=room_subtotal,
            service_charge=service_charge,
            vat_amount=vat_amount,
            total_amount=total_amount,
            paid_amount=payload.paid_amount,
            special_requests=payload.special_requests,
            require_vat_invoice=payload.require_vat_invoice,
            status=BookingStatus.CONFIRMED,
            expires_at=None,
        )
        db.add(booking)
        db.flush()

        for item, quote in zip(payload.items, quotes, strict=True):
            policy = dict(quote["policy_snapshot_json"])
            policy["commission_rate"] = "0.0000"
            db.add(
                BookingItem(
                    booking_id=booking.booking_id,
                    room_type_id=item.room_type_id,
                    rate_plan_id=item.rate_plan_id,
                    rooms_count=item.rooms_count,
                    num_adults=item.num_adults,
                    num_children=item.num_children,
                    unit_price_snapshot=int(quote["unit_price_snapshot"]),
                    policy_snapshot_json=policy,
                    subtotal=int(quote["price"]["total_amount"]),
                )
            )

        db.add(
            BookingLog(
                booking_id=booking.booking_id,
                old_status=None,
                new_status=BookingStatus.CONFIRMED,
                reason="Walk-in booking created at front desk (0% commission)",
                changed_by_user_id=actor.user_id,
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        for hid in hold_ids:
            release_hold(hid)
        raise

    db.refresh(booking)
    return _build_booking_response(db, booking)


def list_my_bookings(db: Session, actor: AuthUser) -> list[BookingResponse]:
    stmt = select(Booking)
    if actor.role == "ADMIN":
        pass
    elif actor.role in ("HOTEL_PARTNER", "HOTEL_STAFF") and actor.hotel_id is not None:
        stmt = stmt.where(Booking.hotel_id == actor.hotel_id)
    else:
        stmt = stmt.where(Booking.customer_id == actor.user_id)

    rows = list(db.scalars(stmt.order_by(Booking.created_at.desc())))
    return [_build_booking_response(db, b) for b in rows]


def get_booking_detail(db: Session, booking_id: uuid.UUID, actor: AuthUser) -> BookingResponse:
    booking = _get_booking_or_404(db, booking_id)
    _ensure_booking_access(booking, actor)
    return _build_booking_response(db, booking)


def get_booking_internal(db: Session, booking_id: uuid.UUID) -> BookingResponse:
    booking = _get_booking_or_404(db, booking_id)
    return _build_booking_response(db, booking)


def modify_booking(
    db: Session,
    booking_id: uuid.UUID,
    actor: AuthUser,
    payload: BookingModifyRequest,
) -> BookingResponse:
    booking = _get_booking_or_404(db, booking_id)
    _ensure_booking_access(booking, actor)
    if booking.status not in (
        BookingStatus.PENDING_PAYMENT,
        BookingStatus.CONFIRMED,
        BookingStatus.PARTIALLY_PAID,
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot modify booking in status {booking.status.value}",
        )

    old_items = list(db.scalars(select(BookingItem).where(BookingItem.booking_id == booking.booking_id)))
    old_hold_ids = [
        item.policy_snapshot_json["hold_id"]
        for item in old_items
        if isinstance(item.policy_snapshot_json, dict) and item.policy_snapshot_json.get("hold_id")
    ]

    # Hold new dates first so the customer never loses existing rooms if the new dates are sold out.
    quotes, new_hold_ids, room_subtotal, service_charge, vat_amount, total_amount = _quote_and_hold_items(
        booking_id=booking.booking_id,
        hotel_id=booking.hotel_id,
        check_in_date=payload.check_in_date,
        check_out_date=payload.check_out_date,
        items=payload.items,
    )

    try:
        if booking.status in (BookingStatus.CONFIRMED, BookingStatus.PARTIALLY_PAID):
            for hid in new_hold_ids:
                confirm_hold(hid)

        for old_item in old_items:
            db.delete(old_item)
        db.flush()

        booking.check_in_date = payload.check_in_date
        booking.check_out_date = payload.check_out_date
        booking.room_subtotal = room_subtotal
        booking.service_charge = service_charge
        booking.vat_amount = vat_amount
        booking.total_amount = total_amount
        if payload.special_requests is not None:
            booking.special_requests = payload.special_requests

        for item, quote in zip(payload.items, quotes, strict=True):
            db.add(
                BookingItem(
                    booking_id=booking.booking_id,
                    room_type_id=item.room_type_id,
                    rate_plan_id=item.rate_plan_id,
                    rooms_count=item.rooms_count,
                    num_adults=item.num_adults,
                    num_children=item.num_children,
                    unit_price_snapshot=int(quote["unit_price_snapshot"]),
                    policy_snapshot_json=quote["policy_snapshot_json"],
                    subtotal=int(quote["price"]["total_amount"]),
                )
            )

        db.add(
            BookingLog(
                booking_id=booking.booking_id,
                old_status=booking.status,
                new_status=booking.status,
                reason=f"Modified stay dates to {payload.check_in_date} -> {payload.check_out_date}",
                changed_by_user_id=actor.user_id,
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        for hid in new_hold_ids:
            release_hold(hid)
        raise

    for old_hid in old_hold_ids:
        release_hold(old_hid)

    recipient = booking.primary_guest_email or actor.email
    publish_email_event(
        user_id=actor.user_id,
        email_type="MODIFICATION",
        recipient_email=recipient,
        subject=f"Booking Modified - {booking.booking_code}",
        body=f"Your booking {booking.booking_code} was updated to {booking.check_in_date} - {booking.check_out_date}.",
    )
    db.refresh(booking)
    return _build_booking_response(db, booking)


def request_booking_otp(
    db: Session,
    booking_id: uuid.UUID,
    actor: AuthUser,
    payload: BookingOtpRequest,
) -> BookingOtpResponse:
    booking = _get_booking_or_404(db, booking_id)
    _ensure_booking_access(booking, actor)
    purpose = payload.purpose.strip().upper()
    code = generate_and_store_otp(purpose, actor.user_id, booking.booking_id)

    recipient = booking.primary_guest_email or actor.email
    publish_email_event(
        user_id=actor.user_id,
        email_type="OTP",
        recipient_email=recipient,
        subject=f"Verification OTP ({purpose}) - {booking.booking_code}",
        body=f"Your 6-digit OTP code is {code}. It expires in {settings.otp_ttl_seconds} seconds.",
    )
    return BookingOtpResponse(
        purpose=purpose,
        expires_in_seconds=settings.otp_ttl_seconds,
        dev_otp_code=code,
    )


def _calculate_refund_amount(booking: Booking, items: list[BookingItem]) -> int:
    if booking.paid_amount <= 0 or not items:
        return 0

    first_policy = items[0].policy_snapshot_json or {}
    if not first_policy.get("is_refundable", True):
        return 0

    free_cancel_hours = first_policy.get("free_cancel_hours")
    if free_cancel_hours is None:
        return booking.paid_amount

    checkin_dt = datetime.combine(booking.check_in_date, time(14, 0), tzinfo=VN_TZ)
    hours_until = (checkin_dt - datetime.now(VN_TZ)).total_seconds() / 3600.0
    if hours_until >= int(free_cancel_hours):
        return booking.paid_amount
    return _round_vnd(Decimal(booking.paid_amount) * Decimal("0.5"))


def cancel_booking(
    db: Session,
    booking_id: uuid.UUID,
    actor: AuthUser,
    payload: BookingCancelRequest,
) -> BookingResponse:
    booking = _get_booking_or_404(db, booking_id)
    _ensure_booking_access(booking, actor)
    _assert_transition(booking.status, BookingStatus.CANCELLED)
    verify_otp("CANCEL", actor.user_id, booking.booking_id, payload.otp_code)

    items = list(db.scalars(select(BookingItem).where(BookingItem.booking_id == booking.booking_id)))
    hold_ids = [
        item.policy_snapshot_json["hold_id"]
        for item in items
        if isinstance(item.policy_snapshot_json, dict) and item.policy_snapshot_json.get("hold_id")
    ]
    refund_amount = _calculate_refund_amount(booking, items)

    old_status = booking.status
    booking.status = BookingStatus.CANCELLED
    db.add(
        BookingLog(
            booking_id=booking.booking_id,
            old_status=old_status,
            new_status=BookingStatus.CANCELLED,
            reason=payload.reason or "Cancelled by customer",
            changed_by_user_id=actor.user_id,
        )
    )
    db.commit()

    for hid in hold_ids:
        release_hold(hid)

    if refund_amount > 0:
        trigger_refund(booking.booking_id, refund_amount, payload.reason or "Booking cancellation refund")

    recipient = booking.primary_guest_email or actor.email
    publish_email_event(
        user_id=actor.user_id,
        email_type="CANCELLATION",
        recipient_email=recipient,
        subject=f"Booking Cancelled - {booking.booking_code}",
        body=f"Booking {booking.booking_code} is cancelled. Refund eligible: {refund_amount} VND.",
    )
    db.refresh(booking)
    return _build_booking_response(db, booking)


def mark_no_show(
    db: Session,
    booking_id: uuid.UUID,
    actor: AuthUser,
    payload: BookingNoShowRequest,
) -> BookingResponse:
    booking = _get_booking_or_404(db, booking_id)
    _ensure_booking_access(booking, actor)
    _assert_transition(booking.status, BookingStatus.NO_SHOW)

    items = list(db.scalars(select(BookingItem).where(BookingItem.booking_id == booking.booking_id)))
    hold_ids = [
        item.policy_snapshot_json["hold_id"]
        for item in items
        if isinstance(item.policy_snapshot_json, dict) and item.policy_snapshot_json.get("hold_id")
    ]

    old_status = booking.status
    booking.status = BookingStatus.NO_SHOW
    db.add(
        BookingLog(
            booking_id=booking.booking_id,
            old_status=old_status,
            new_status=BookingStatus.NO_SHOW,
            reason=payload.reason or "Guest did not arrive (No-show)",
            changed_by_user_id=actor.user_id,
        )
    )
    db.commit()

    for hid in hold_ids:
        release_hold(hid)

    db.refresh(booking)
    return _build_booking_response(db, booking)


def expire_booking_if_pending(db: Session, booking_id: uuid.UUID) -> Booking | None:
    booking = db.scalar(select(Booking).where(Booking.booking_id == booking_id))
    if booking is None or booking.status != BookingStatus.PENDING_PAYMENT:
        return booking

    items = list(db.scalars(select(BookingItem).where(BookingItem.booking_id == booking.booking_id)))
    hold_ids = [
        item.policy_snapshot_json["hold_id"]
        for item in items
        if isinstance(item.policy_snapshot_json, dict) and item.policy_snapshot_json.get("hold_id")
    ]
    booking.status = BookingStatus.EXPIRED
    db.add(
        BookingLog(
            booking_id=booking.booking_id,
            old_status=BookingStatus.PENDING_PAYMENT,
            new_status=BookingStatus.EXPIRED,
            reason="Payment window (15m) expired",
            changed_by_user_id=None,
        )
    )
    db.commit()

    for hid in hold_ids:
        expire_hold(hid)

    db.refresh(booking)
    return booking


def apply_payment_succeeded(
    db: Session,
    booking_id: uuid.UUID,
    paid_amount: int,
    allow_expired_recovery: bool = False,
    payment_id: uuid.UUID | None = None,
) -> BookingResponse:
    booking = _get_booking_or_404(db, booking_id)
    if payment_id is not None:
        marker = f"[payment:{payment_id}]"
        already_applied = db.scalar(
            select(BookingLog).where(BookingLog.booking_id == booking_id, BookingLog.reason.contains(marker))
        )
        if already_applied is not None:
            return _build_booking_response(db, booking)

    if booking.status == BookingStatus.EXPIRED and not allow_expired_recovery:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Booking already expired")

    old_status = booking.status
    booking.paid_amount = booking.paid_amount + paid_amount
    new_status = BookingStatus.CONFIRMED if booking.paid_amount >= booking.total_amount else BookingStatus.PARTIALLY_PAID
    booking.status = new_status

    items = list(db.scalars(select(BookingItem).where(BookingItem.booking_id == booking.booking_id)))
    for item in items:
        hid = item.policy_snapshot_json.get("hold_id") if isinstance(item.policy_snapshot_json, dict) else None
        if hid and old_status != BookingStatus.EXPIRED:
            confirm_hold(hid)

    reason = f"Payment received ({paid_amount} VND)"
    if payment_id is not None:
        reason = f"{reason} [payment:{payment_id}]"

    db.add(
        BookingLog(
            booking_id=booking.booking_id,
            old_status=old_status,
            new_status=new_status,
            reason=reason,
            changed_by_user_id=None,
        )
    )
    db.commit()
    db.refresh(booking)
    return _build_booking_response(db, booking)


def mark_booking_completed(db: Session, booking_id: uuid.UUID) -> BookingResponse:
    booking = _get_booking_or_404(db, booking_id)
    _assert_transition(booking.status, BookingStatus.COMPLETED)
    old_status = booking.status
    booking.status = BookingStatus.COMPLETED
    db.add(
        BookingLog(
            booking_id=booking.booking_id,
            old_status=old_status,
            new_status=BookingStatus.COMPLETED,
            reason="Stay checked out and folio settled",
            changed_by_user_id=None,
        )
    )
    db.commit()
    db.refresh(booking)
    return _build_booking_response(db, booking)


def mark_booking_overpaid_conflict(db: Session, booking_id: uuid.UUID) -> BookingResponse:
    booking = _get_booking_or_404(db, booking_id)
    _assert_transition(booking.status, BookingStatus.OVERPAID_CONFLICT)
    old_status = booking.status
    booking.status = BookingStatus.OVERPAID_CONFLICT
    db.add(
        BookingLog(
            booking_id=booking.booking_id,
            old_status=old_status,
            new_status=BookingStatus.OVERPAID_CONFLICT,
            reason="Late webhook arrived after hold expired and rooms sold out; auto-refund initiated",
            changed_by_user_id=None,
        )
    )
    db.commit()
    db.refresh(booking)
    return _build_booking_response(db, booking)
