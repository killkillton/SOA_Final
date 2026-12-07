import logging
import secrets
import string
import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import (
    confirm_hold,
    create_hold,
    expire_hold,
    fetch_quote,
    get_hotel_internal,
    get_stays_by_booking,
    invalidate_stays_for_booking,
    list_partner_hotels_internal,
    register_vat_invoice_internal,
    release_hold,
    trigger_cancel_settlement,
    trigger_modify_settlement,
)
from app.config import settings
from app.models import Booking, BookingItem, BookingLog, BookingSource, BookingStatus
from app.mq import publish_booking_delay_15m, publish_booking_event, publish_email_event
from app.redis_client import (
    generate_and_store_otp,
    get_idempotency_booking_id,
    set_idempotency_booking_id,
    verify_otp,
)
from app.schemas import (
    BookingCancelPreviewResponse,
    BookingCancelRequest,
    BookingCreateRequest,
    BookingItemInput,
    BookingModifyRequest,
    BookingNoShowRequest,
    BookingOtpRequest,
    BookingOtpResponse,
    BookingResponse,
    CancelItemBreakdown,
    InternalMarkPaidRequest,
    LateArrivalRequest,
    WalkInBookingCreateRequest,
)
from app.security import AuthUser

VN_TZ = timezone(timedelta(hours=7))
logger = logging.getLogger(__name__)

ALLOWED_BOOKING_TRANSITIONS: dict[BookingStatus, set[BookingStatus]] = {
    BookingStatus.PENDING_PAYMENT: {
        BookingStatus.CONFIRMED,
        BookingStatus.PARTIALLY_PAID,
        BookingStatus.EXPIRED,
        BookingStatus.CANCELLED,
    },
    BookingStatus.PARTIALLY_PAID: {
        BookingStatus.CONFIRMED,
        BookingStatus.CHECKED_IN,
        BookingStatus.CANCELLED,
        BookingStatus.NO_SHOW,
    },
    BookingStatus.CONFIRMED: {
        BookingStatus.CHECKED_IN,
        BookingStatus.CANCELLED,
        BookingStatus.COMPLETED,
        BookingStatus.NO_SHOW,
    },
    BookingStatus.CHECKED_IN: {
        BookingStatus.COMPLETED,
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


def _build_booking_response(
    db: Session,
    booking: Booking,
    *,
    refund_status: str | None = None,
    price_diff: int | None = None,
    additional_amount_due: int | None = None,
) -> BookingResponse:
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
    resp.refund_status = refund_status
    resp.price_diff = price_diff
    resp.additional_amount_due = additional_amount_due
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


def _ensure_hotel_actor_access(hotel_id: uuid.UUID, actor: AuthUser) -> None:
    if actor.role == "ADMIN":
        return
    if actor.role == "HOTEL_STAFF":
        if actor.hotel_id is not None and actor.hotel_id == hotel_id:
            return
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this hotel")
    if actor.role == "HOTEL_PARTNER":
        if actor.hotel_id is not None and actor.hotel_id == hotel_id:
            return
        hotel = get_hotel_internal(hotel_id)
        if hotel is not None and hotel.get("partner_user_id") == str(actor.user_id):
            return
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this hotel")
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this hotel")


def _ensure_booking_access(booking: Booking, actor: AuthUser) -> None:
    if actor.role == "ADMIN":
        return
    if actor.role in ("HOTEL_PARTNER", "HOTEL_STAFF"):
        _ensure_hotel_actor_access(booking.hotel_id, actor)
        return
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
            source=BookingSource.OTA,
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
                reason="OTA booking created with 15m hold",
                changed_by_user_id=actor.user_id,
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        for hid in hold_ids:
            release_hold(hid)
        raise

    if payload.require_vat_invoice and payload.vat_info is not None:
        register_vat_invoice_internal(
            booking.booking_id,
            payload.vat_info.model_dump(mode="json"),
            room_subtotal + service_charge,
            vat_amount,
            total_amount,
        )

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
    _ensure_hotel_actor_access(hotel_id, actor)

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

    if payload.require_vat_invoice and payload.vat_info is not None:
        register_vat_invoice_internal(
            booking.booking_id,
            payload.vat_info.model_dump(mode="json"),
            room_subtotal + service_charge,
            vat_amount,
            total_amount,
        )

    db.refresh(booking)
    return _build_booking_response(db, booking)


def list_my_bookings(
    db: Session,
    actor: AuthUser,
    hotel_id: uuid.UUID | None = None,
) -> list[BookingResponse]:
    stmt = select(Booking)
    if actor.role == "ADMIN":
        if hotel_id is not None:
            stmt = stmt.where(Booking.hotel_id == hotel_id)
    elif actor.role == "HOTEL_STAFF":
        if actor.hotel_id is None:
            return []
        if hotel_id is not None and hotel_id != actor.hotel_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this hotel")
        stmt = stmt.where(Booking.hotel_id == actor.hotel_id)
    elif actor.role == "HOTEL_PARTNER":
        owned_ids: set[uuid.UUID] = set()
        if actor.hotel_id is not None:
            owned_ids.add(actor.hotel_id)
        for h in list_partner_hotels_internal(actor.user_id):
            try:
                owned_ids.add(uuid.UUID(str(h["hotel_id"])))
            except (KeyError, ValueError):
                continue
        if hotel_id is not None:
            if hotel_id not in owned_ids:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this hotel")
            stmt = stmt.where(Booking.hotel_id == hotel_id)
        elif not owned_ids:
            return []
        else:
            stmt = stmt.where(Booking.hotel_id.in_(owned_ids))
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


def _any_stay_checked_in_or_out(booking_id: uuid.UUID) -> bool:
    stays = get_stays_by_booking(booking_id)
    return any(s.get("status") in ("CHECKED_IN", "CHECKED_OUT") for s in stays)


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
    if _any_stay_checked_in_or_out(booking.booking_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot modify booking after guest check-in; use front desk folio adjustments",
        )

    old_total = booking.total_amount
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

    price_diff = total_amount - old_total
    additional_due = max(0, total_amount - booking.paid_amount)
    refund_due = max(0, booking.paid_amount - total_amount)
    old_status = booking.status

    try:
        if old_status in (BookingStatus.CONFIRMED, BookingStatus.PARTIALLY_PAID):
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

        if booking.paid_amount > 0:
            if total_amount > booking.paid_amount:
                booking.status = BookingStatus.PARTIALLY_PAID
            elif total_amount < booking.paid_amount:
                booking.paid_amount = total_amount
                booking.refunded_amount = booking.refunded_amount + refund_due
                booking.status = BookingStatus.CONFIRMED
            else:
                booking.status = BookingStatus.CONFIRMED

        for item, quote in zip(payload.items, quotes, strict=True):
            policy = dict(quote["policy_snapshot_json"])
            if booking.source == BookingSource.WALK_IN:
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

        diff_note = f"price_diff={price_diff}"
        if refund_due > 0:
            diff_note = f"{diff_note}, refund_due={refund_due}"
        elif additional_due > 0 and booking.paid_amount > 0:
            diff_note = f"{diff_note}, additional_due={additional_due}"

        db.add(
            BookingLog(
                booking_id=booking.booking_id,
                old_status=old_status,
                new_status=booking.status,
                reason=f"Modified stay dates to {payload.check_in_date} -> {payload.check_out_date} ({diff_note})",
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

    refund_status: str | None = None
    if refund_due > 0 or booking.require_vat_invoice:
        settlement = trigger_modify_settlement(
            booking_id=booking.booking_id,
            new_room_subtotal=room_subtotal,
            new_service_charge=service_charge,
            new_vat_amount=vat_amount,
            new_total_amount=total_amount,
            refund_amount=refund_due,
            reason="Booking modification settlement",
        )
        if settlement:
            refund_status = settlement.get("refund_status")

    recipient = booking.primary_guest_email or actor.email
    publish_email_event(
        user_id=actor.user_id,
        email_type="MODIFICATION",
        recipient_email=recipient,
        subject=f"Booking Modified - {booking.booking_code}",
        body=(
            f"Your booking {booking.booking_code} was updated to {booking.check_in_date} - {booking.check_out_date}. "
            f"New total: {total_amount} VND (diff: {price_diff:+d} VND, refund: {refund_due} VND)."
        ),
    )
    db.refresh(booking)
    return _build_booking_response(
        db,
        booking,
        refund_status=refund_status,
        price_diff=price_diff,
        additional_amount_due=additional_due if booking.paid_amount > 0 else total_amount,
    )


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


def _parse_hhmm(value: str, fallback: time) -> time:
    try:
        parts = value.strip().split(":")
        return time(int(parts[0]), int(parts[1]) if len(parts) > 1 else 0)
    except (ValueError, IndexError):
        return fallback


def _allocate_item_totals(booking: Booking, items: list[BookingItem]) -> list[int]:
    if not items:
        return []
    sub_sum = sum(int(i.subtotal or 0) for i in items)
    if sub_sum == booking.total_amount:
        return [int(i.subtotal) for i in items]
    if sub_sum <= 0:
        base = booking.total_amount // len(items)
        totals = [base for _ in items]
        totals[-1] += booking.total_amount - sum(totals)
        return totals

    totals: list[int] = []
    allocated = 0
    for idx, item in enumerate(items):
        if idx == len(items) - 1:
            totals.append(max(0, booking.total_amount - allocated))
        else:
            share = _round_vnd(Decimal(booking.total_amount) * Decimal(int(item.subtotal)) / Decimal(sub_sum))
            totals.append(share)
            allocated += share
    return totals


def _calculate_cancellation_breakdown(
    booking: Booking,
    items: list[BookingItem],
    now_vn: datetime | None = None,
) -> tuple[int, int, int, bool, list[CancelItemBreakdown]]:
    ref_vn = now_vn.astimezone(VN_TZ) if now_vn is not None else datetime.now(VN_TZ)
    item_totals = _allocate_item_totals(booking, items)
    if booking.status == BookingStatus.PENDING_PAYMENT or int(booking.paid_amount) <= 0:
        breakdowns = []
        for item, item_total in zip(items, item_totals, strict=True):
            policy = item.policy_snapshot_json or {}
            is_refundable = bool(policy.get("is_refundable", True))
            free_cancel_hours = policy.get("free_cancel_hours")
            checkin_time = _parse_hhmm(str(policy.get("check_in_time") or "14:00"), time(14, 0))
            checkin_dt = datetime.combine(booking.check_in_date, checkin_time, tzinfo=VN_TZ)
            deadline = (
                checkin_dt - timedelta(hours=int(free_cancel_hours))
                if is_refundable and free_cancel_hours is not None
                else None
            )
            breakdowns.append(
                CancelItemBreakdown(
                    item_id=item.item_id,
                    room_type_id=item.room_type_id,
                    item_total=int(item_total),
                    is_refundable=is_refundable,
                    free_cancel_hours=int(free_cancel_hours) if free_cancel_hours is not None else None,
                    free_cancel_deadline=deadline,
                    penalty_rate=Decimal("0.0000"),
                    penalty_amount=0,
                )
            )
        return 0, 0, 0, True, breakdowns

    breakdowns: list[CancelItemBreakdown] = []

    for item, item_total in zip(items, item_totals, strict=True):
        policy = item.policy_snapshot_json or {}
        is_refundable = bool(policy.get("is_refundable", True))
        free_cancel_hours = policy.get("free_cancel_hours")
        checkin_time = _parse_hhmm(str(policy.get("check_in_time") or "14:00"), time(14, 0))
        checkin_dt = datetime.combine(booking.check_in_date, checkin_time, tzinfo=VN_TZ)
        deadline = (
            checkin_dt - timedelta(hours=int(free_cancel_hours))
            if is_refundable and free_cancel_hours is not None
            else None
        )

        if not is_refundable:
            penalty_rate = Decimal("1.0000")
            penalty_amount = int(item_total)
        elif deadline is None or ref_vn <= deadline:
            penalty_rate = Decimal("0.0000")
            penalty_amount = 0
        else:
            penalty_rate = Decimal(str(policy.get("cancellation_penalty_rate", "0.5000")))
            penalty_amount = _round_vnd(Decimal(int(item_total)) * penalty_rate)

        breakdowns.append(
            CancelItemBreakdown(
                item_id=item.item_id,
                room_type_id=item.room_type_id,
                item_total=int(item_total),
                is_refundable=is_refundable,
                free_cancel_hours=int(free_cancel_hours) if free_cancel_hours is not None else None,
                free_cancel_deadline=deadline,
                penalty_rate=penalty_rate,
                penalty_amount=int(penalty_amount),
            )
        )

    scheduled_penalty = min(int(booking.total_amount), sum(int(b.penalty_amount) for b in breakdowns))
    retained_penalty = min(int(booking.paid_amount), scheduled_penalty)
    refund_amount = max(0, int(booking.paid_amount) - retained_penalty)
    is_free = scheduled_penalty == 0
    return scheduled_penalty, retained_penalty, refund_amount, is_free, breakdowns


def preview_cancel_booking(
    db: Session,
    booking_id: uuid.UUID,
    actor: AuthUser,
    now_vn: datetime | None = None,
) -> BookingCancelPreviewResponse:
    booking = _get_booking_or_404(db, booking_id)
    _ensure_booking_access(booking, actor)

    items = list(db.scalars(select(BookingItem).where(BookingItem.booking_id == booking.booking_id)))
    scheduled_penalty, retained_penalty, refund_amount, is_free, breakdowns = _calculate_cancellation_breakdown(
        booking, items, now_vn=now_vn
    )

    can_cancel = booking.status in (
        BookingStatus.PENDING_PAYMENT,
        BookingStatus.PARTIALLY_PAID,
        BookingStatus.CONFIRMED,
    )
    block_reason: str | None = None
    if not can_cancel:
        block_reason = f"Booking cannot be cancelled in status {booking.status.value}"
    elif _any_stay_checked_in_or_out(booking.booking_id):
        can_cancel = False
        block_reason = "Guest has already checked in; please process Early Check-out at front desk"

    deadlines = [b.free_cancel_deadline for b in breakdowns if b.free_cancel_deadline is not None]
    overall_deadline = (
        min(deadlines)
        if breakdowns and all(b.is_refundable and b.free_cancel_deadline is not None for b in breakdowns)
        else None
    )

    return BookingCancelPreviewResponse(
        booking_id=booking.booking_id,
        booking_code=booking.booking_code,
        status=booking.status,
        total_amount=int(booking.total_amount),
        paid_amount=int(booking.paid_amount),
        scheduled_penalty_amount=scheduled_penalty,
        retained_penalty_amount=retained_penalty,
        refund_amount=refund_amount,
        is_free_cancel=is_free,
        free_cancel_deadline=overall_deadline,
        can_cancel=can_cancel,
        block_reason=block_reason,
        item_breakdowns=breakdowns,
    )


def cancel_booking(
    db: Session,
    booking_id: uuid.UUID,
    actor: AuthUser,
    payload: BookingCancelRequest,
    now_vn: datetime | None = None,
) -> BookingResponse:
    booking = _get_booking_or_404(db, booking_id)
    _ensure_booking_access(booking, actor)
    if booking.status not in (
        BookingStatus.PENDING_PAYMENT,
        BookingStatus.PARTIALLY_PAID,
        BookingStatus.CONFIRMED,
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Booking cannot be cancelled in status {booking.status.value}",
        )
    _assert_transition(booking.status, BookingStatus.CANCELLED)

    if _any_stay_checked_in_or_out(booking.booking_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Guest has already checked in; cannot cancel booking online",
        )

    verify_otp("CANCEL", actor.user_id, booking.booking_id, payload.otp_code)

    items = list(db.scalars(select(BookingItem).where(BookingItem.booking_id == booking.booking_id)))
    hold_ids = [
        item.policy_snapshot_json["hold_id"]
        for item in items
        if isinstance(item.policy_snapshot_json, dict) and item.policy_snapshot_json.get("hold_id")
    ]
    scheduled_penalty, retained_penalty, refund_amount, _is_free, _breakdowns = _calculate_cancellation_breakdown(
        booking, items, now_vn=now_vn
    )

    now = datetime.now(timezone.utc)
    old_status = booking.status
    booking.status = BookingStatus.CANCELLED
    booking.cancelled_at = now
    booking.cancellation_penalty_amount = retained_penalty
    booking.refunded_amount = refund_amount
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

    invalidate_stays_for_booking(booking.booking_id, "CANCELLED")
    try:
        publish_booking_event(
            "booking.cancelled",
            {"booking_id": str(booking.booking_id), "reason_status": "CANCELLED"},
        )
    except Exception as exc:
        logger.warning("Non-blocking failure publishing booking.cancelled for %s: %s", booking.booking_id, exc)

    settlement = trigger_cancel_settlement(
        booking_id=booking.booking_id,
        refund_amount=refund_amount,
        retained_penalty_amount=retained_penalty,
        reason=payload.reason or "Booking cancellation refund",
        simulate_gateway_failure=payload.simulate_gateway_failure,
    )
    refund_status = settlement.get("refund_status") if settlement else None

    recipient = booking.primary_guest_email or actor.email
    if recipient:
        status_note = f" Refund status: {refund_status}." if refund_status else ""
        try:
            publish_email_event(
                user_id=actor.user_id,
                email_type="CANCELLATION",
                recipient_email=recipient,
                subject=f"Booking Cancelled - {booking.booking_code}",
                body=(
                    f"Booking {booking.booking_code} is cancelled. "
                    f"Scheduled penalty: {scheduled_penalty} VND, Retained: {retained_penalty} VND, "
                    f"Refund amount: {refund_amount} VND.{status_note}"
                ),
            )
        except Exception as exc:
            logger.warning("Non-blocking failure publishing cancellation email for %s: %s", booking.booking_id, exc)
    db.refresh(booking)
    return _build_booking_response(db, booking, refund_status=refund_status)


def notify_late_arrival(
    db: Session,
    booking_id: uuid.UUID,
    actor: AuthUser,
    payload: LateArrivalRequest,
) -> BookingResponse:
    booking = _get_booking_or_404(db, booking_id)
    _ensure_booking_access(booking, actor)
    if booking.status not in (BookingStatus.CONFIRMED, BookingStatus.PARTIALLY_PAID):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot flag late arrival for booking in status {booking.status.value}",
        )
    booking.late_arrival_notified = True
    db.add(
        BookingLog(
            booking_id=booking.booking_id,
            old_status=booking.status,
            new_status=booking.status,
            reason=f"LATE_ARRIVAL notified: {payload.note or 'Guest arriving late'}",
            changed_by_user_id=actor.user_id,
        )
    )
    db.commit()
    db.refresh(booking)
    return _build_booking_response(db, booking)


def _execute_no_show(
    db: Session,
    booking: Booking,
    changed_by_user_id: uuid.UUID | None,
    reason: str,
) -> BookingResponse:
    _assert_transition(booking.status, BookingStatus.NO_SHOW)
    if _any_stay_checked_in_or_out(booking.booking_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot mark NO_SHOW: guest has already checked in",
        )

    items = list(db.scalars(select(BookingItem).where(BookingItem.booking_id == booking.booking_id)))
    hold_ids = [
        item.policy_snapshot_json["hold_id"]
        for item in items
        if isinstance(item.policy_snapshot_json, dict) and item.policy_snapshot_json.get("hold_id")
    ]

    old_status = booking.status
    booking.status = BookingStatus.NO_SHOW
    booking.cancellation_penalty_amount = booking.paid_amount
    db.add(
        BookingLog(
            booking_id=booking.booking_id,
            old_status=old_status,
            new_status=BookingStatus.NO_SHOW,
            reason=reason,
            changed_by_user_id=changed_by_user_id,
        )
    )
    db.commit()

    # Release only remaining nights [check_in_date + 1, check_out_date), retaining night 1.
    release_from = booking.check_in_date + timedelta(days=1)
    for hid in hold_ids:
        release_hold(hid, from_date=release_from)

    invalidate_stays_for_booking(booking.booking_id, "NO_SHOW")
    publish_booking_event(
        "booking.no_show",
        {"booking_id": str(booking.booking_id), "reason_status": "NO_SHOW"},
    )
    trigger_cancel_settlement(
        booking_id=booking.booking_id,
        refund_amount=0,
        retained_penalty_amount=booking.paid_amount,
        reason=reason,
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
    return _execute_no_show(
        db,
        booking,
        actor.user_id,
        payload.reason or "Guest did not arrive (No-show)",
    )


def process_overdue_no_shows(db: Session, now_vn: datetime | None = None) -> list[uuid.UUID]:
    ref_vn = now_vn.astimezone(VN_TZ) if now_vn is not None else datetime.now(VN_TZ)
    candidates = list(
        db.scalars(
            select(Booking).where(
                Booking.status.in_([BookingStatus.CONFIRMED, BookingStatus.PARTIALLY_PAID]),
                Booking.late_arrival_notified.is_(False),
            )
        )
    )
    marked_ids: list[uuid.UUID] = []
    for booking in candidates:
        cutoff_dt = datetime.combine(booking.check_in_date + timedelta(days=1), time(12, 0), tzinfo=VN_TZ)
        if ref_vn < cutoff_dt:
            continue
        if _any_stay_checked_in_or_out(booking.booking_id):
            continue
        try:
            _execute_no_show(
                db,
                booking,
                None,
                f"Auto No-Show cutoff reached ({cutoff_dt.isoformat()})",
            )
            marked_ids.append(booking.booking_id)
        except HTTPException:
            continue
    return marked_ids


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
    if booking.status in (
        BookingStatus.CANCELLED,
        BookingStatus.NO_SHOW,
        BookingStatus.COMPLETED,
        BookingStatus.OVERPAID_CONFLICT,
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot apply payment to booking in status {booking.status.value}",
        )

    old_status = booking.status
    booking.paid_amount = booking.paid_amount + paid_amount
    if old_status == BookingStatus.CHECKED_IN:
        new_status = BookingStatus.CHECKED_IN
    elif booking.paid_amount >= booking.total_amount:
        new_status = BookingStatus.CONFIRMED
    else:
        new_status = BookingStatus.PARTIALLY_PAID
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


def mark_booking_checked_in(db: Session, booking_id: uuid.UUID) -> BookingResponse:
    booking = _get_booking_or_404(db, booking_id)
    _assert_transition(booking.status, BookingStatus.CHECKED_IN)
    if booking.status == BookingStatus.CHECKED_IN:
        return _build_booking_response(db, booking)

    old_status = booking.status
    booking.status = BookingStatus.CHECKED_IN
    db.add(
        BookingLog(
            booking_id=booking.booking_id,
            old_status=old_status,
            new_status=BookingStatus.CHECKED_IN,
            reason="Guest checked in at front desk",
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


def list_hotel_bookings_internal(
    db: Session,
    hotel_id: uuid.UUID,
    start_date: date | None = None,
    end_date: date | None = None,
) -> list[BookingResponse]:
    stmt = select(Booking).where(Booking.hotel_id == hotel_id)
    if start_date is not None and end_date is not None:
        stmt = stmt.where(Booking.check_in_date < end_date, Booking.check_out_date > start_date)
    rows = list(db.scalars(stmt.order_by(Booking.check_in_date.asc(), Booking.created_at.asc())))
    return [_build_booking_response(db, b) for b in rows]
