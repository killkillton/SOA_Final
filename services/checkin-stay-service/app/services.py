import re
import secrets
import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import (
    complete_booking,
    create_extra_charge_payment,
    get_booking,
    get_hotel_internal,
    list_hotel_bookings_internal,
    list_hotel_physical_rooms_internal,
    list_partner_hotels_internal,
    mark_booking_checked_in,
    update_physical_room_status,
)
from app.crypto import encrypt_document_number, mask_document_number
from app.models import (
    DepositStatus,
    FolioItem,
    FolioItemType,
    FolioStatus,
    RoomAssignmentReason,
    Stay,
    StayGuest,
    StayRoomAssignment,
    StayStatus,
)
from app.schemas import (
    ActiveStaySummary,
    CheckOutRequest,
    CheckoutPreviewResponse,
    FloorGroup,
    FloorMapResponse,
    FloorMapRoom,
    FolioItemCreateRequest,
    RoomRackBlock,
    RoomRackResponse,
    RoomRackRoomRow,
    RoomRackTypeGroup,
    SettleDepositRequest,
    StaffOpsSummary,
    StayCheckInRequest,
    StayMoveRoomRequest,
    StayResponse,
    UnassignedStayItem,
)
from app.security import AuthUser

VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
ALLOWED_CHECKIN_BOOKING_STATUSES = {"CONFIRMED", "PARTIALLY_PAID", "CHECKED_IN"}


def _round_vnd(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _get_stay_or_404(db: Session, stay_id: uuid.UUID) -> Stay:
    stay = db.scalar(select(Stay).where(Stay.stay_id == stay_id))
    if stay is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stay not found")
    return stay


def _ensure_stay_access(stay: Stay, actor: AuthUser) -> None:
    if actor.role == "ADMIN":
        return
    if actor.role == "HOTEL_STAFF":
        if actor.hotel_id is not None and actor.hotel_id == stay.hotel_id:
            return
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this hotel")
    if actor.role == "HOTEL_PARTNER":
        if actor.hotel_id is not None and actor.hotel_id == stay.hotel_id:
            return
        hotel = get_hotel_internal(stay.hotel_id)
        if hotel is not None and hotel.get("partner_user_id") == str(actor.user_id):
            return
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this hotel")
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this hotel")


def _evaluate_checkin_eligibility(
    stay: Stay,
    booking: dict | None,
) -> tuple[str | None, bool, str | None]:
    booking_status = booking.get("status") if booking else None
    if not stay.is_qr_valid or stay.status == StayStatus.CANCELLED or booking_status == "CANCELLED":
        return booking_status, False, "Đơn đã bị hủy"
    if stay.status == StayStatus.NO_SHOW or booking_status == "NO_SHOW":
        return booking_status, False, "Đơn đã bị đánh dấu No-Show"
    if booking_status in ("EXPIRED", "OVERPAID_CONFLICT"):
        return booking_status, False, "Đơn đã hết hạn thanh toán"
    if stay.status != StayStatus.WAITING:
        return booking_status, False, f"Trạng thái lưu trú hiện tại: {stay.status.value}"
    if booking_status is not None and booking_status not in ALLOWED_CHECKIN_BOOKING_STATUSES:
        return booking_status, False, f"Trạng thái đơn không hợp lệ để check-in: {booking_status}"
    return booking_status, True, None


def _build_stay_response(
    db: Session,
    stay: Stay,
    booking: dict | None = None,
) -> StayResponse:
    guests = list(db.scalars(select(StayGuest).where(StayGuest.stay_id == stay.stay_id)))
    assignments = list(
        db.scalars(
            select(StayRoomAssignment)
            .where(StayRoomAssignment.stay_id == stay.stay_id)
            .order_by(StayRoomAssignment.assigned_from.asc())
        )
    )
    folio_items = list(
        db.scalars(
            select(FolioItem)
            .where(FolioItem.stay_id == stay.stay_id)
            .order_by(FolioItem.created_at.asc())
        )
    )
    booking_status, can_check_in, block_reason = _evaluate_checkin_eligibility(stay, booking)
    resp = StayResponse.model_validate(stay)
    if booking_status in ("CANCELLED", "NO_SHOW"):
        resp.is_qr_valid = False
    resp.booking_status = booking_status
    resp.can_check_in = can_check_in
    resp.check_in_block_reason = block_reason
    resp.guests = guests
    resp.assignments = assignments
    resp.folio_items = folio_items
    return resp


def create_stay_for_booking(
    db: Session,
    booking_id: uuid.UUID,
    booking_item_id: uuid.UUID,
    hotel_id: uuid.UUID,
) -> Stay:
    existing = db.scalar(select(Stay).where(Stay.booking_item_id == booking_item_id))
    if existing is not None:
        return existing

    stay = Stay(
        booking_id=booking_id,
        booking_item_id=booking_item_id,
        hotel_id=hotel_id,
        voucher_qr_code=f"QR-{secrets.token_hex(6).upper()}",
        is_qr_valid=True,
        status=StayStatus.WAITING,
        folio_status=FolioStatus.OPEN,
        deposit_status=DepositStatus.NONE,
    )
    db.add(stay)
    db.commit()
    db.refresh(stay)
    return stay


def list_stays(db: Session, actor: AuthUser, hotel_id: uuid.UUID | None) -> list[StayResponse]:
    stmt = select(Stay)
    if actor.role == "ADMIN":
        if hotel_id is not None:
            stmt = stmt.where(Stay.hotel_id == hotel_id)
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
                hotel = get_hotel_internal(hotel_id)
                if hotel is None or hotel.get("partner_user_id") != str(actor.user_id):
                    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot list stays for another hotel")
            stmt = stmt.where(Stay.hotel_id == hotel_id)
        else:
            if not owned_ids:
                return []
            stmt = stmt.where(Stay.hotel_id.in_(owned_ids))
    else:
        if actor.hotel_id is None:
            return []
        if hotel_id is not None and hotel_id != actor.hotel_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot list stays for another hotel")
        stmt = stmt.where(Stay.hotel_id == actor.hotel_id)

    stays = list(db.scalars(stmt.order_by(Stay.created_at.desc())))
    return [_build_stay_response(db, s) for s in stays]


def get_stay_detail(db: Session, stay_id: uuid.UUID, actor: AuthUser) -> StayResponse:
    stay = _get_stay_or_404(db, stay_id)
    _ensure_stay_access(stay, actor)
    booking = None
    try:
        booking = get_booking(stay.booking_id)
    except HTTPException:
        pass
    return _build_stay_response(db, stay, booking=booking)


def get_stay_by_qr(db: Session, qr_code: str, actor: AuthUser) -> StayResponse:
    stay = db.scalar(select(Stay).where(Stay.voucher_qr_code == qr_code))
    if stay is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Voucher QR not found")
    _ensure_stay_access(stay, actor)
    booking = None
    try:
        booking = get_booking(stay.booking_id)
    except HTTPException:
        pass
    return _build_stay_response(db, stay, booking=booking)


def _ensure_initial_folio_items(
    db: Session,
    stay: Stay,
    booking: dict,
    staff_id: uuid.UUID,
) -> None:
    existing_items = list(db.scalars(select(FolioItem).where(FolioItem.stay_id == stay.stay_id)))
    if existing_items:
        return

    items = booking.get("items") or []
    if len(items) > 1:
        total_item_sub = sum(int(i.get("subtotal") or 0) for i in items)
        matching = next((i for i in items if i.get("item_id") == str(stay.booking_item_id)), items[0])
        ratio = (
            Decimal(int(matching.get("subtotal") or 0)) / Decimal(total_item_sub)
            if total_item_sub > 0
            else Decimal("1") / Decimal(len(items))
        )
    else:
        ratio = Decimal("1")

    total_amount = int(booking.get("total_amount") or 0)
    paid_amount = int(booking.get("paid_amount") or 0)
    raw_room_sub = booking.get("room_subtotal")
    raw_service = booking.get("service_charge")
    raw_vat = booking.get("vat_amount")

    if raw_room_sub is not None and raw_service is not None and raw_vat is not None:
        room_sub = _round_vnd(Decimal(int(raw_room_sub)) * ratio)
        svc = _round_vnd(Decimal(int(raw_service)) * ratio)
        vat = _round_vnd(Decimal(int(raw_vat)) * ratio)
    else:
        room_sub = _round_vnd(Decimal(total_amount) * ratio)
        svc = 0
        vat = 0

    paid_share = _round_vnd(Decimal(paid_amount) * ratio)

    if room_sub > 0:
        db.add(
            FolioItem(
                stay_id=stay.stay_id,
                item_type=FolioItemType.ROOM_CHARGE,
                description="Room charge",
                amount=room_sub,
                created_by_staff_id=staff_id,
            )
        )
    if svc > 0:
        db.add(
            FolioItem(
                stay_id=stay.stay_id,
                item_type=FolioItemType.SERVICE_CHARGE,
                description="Service charge (5%)",
                amount=svc,
                created_by_staff_id=staff_id,
            )
        )
    if vat > 0:
        db.add(
            FolioItem(
                stay_id=stay.stay_id,
                item_type=FolioItemType.VAT,
                description="VAT",
                amount=vat,
                created_by_staff_id=staff_id,
            )
        )
    if paid_share > 0:
        pay_type = FolioItemType.PAYMENT if booking.get("source") == "WALK_IN" else FolioItemType.ONLINE_PAYMENT
        db.add(
            FolioItem(
                stay_id=stay.stay_id,
                item_type=pay_type,
                description="Prepaid room amount",
                amount=-paid_share,
                created_by_staff_id=staff_id,
            )
        )
    db.flush()
    _recompute_folio_balance(db, stay)


def checkin_stay(
    db: Session,
    stay_id: uuid.UUID,
    actor: AuthUser,
    payload: StayCheckInRequest,
) -> StayResponse:
    stay = _get_stay_or_404(db, stay_id)
    _ensure_stay_access(stay, actor)

    booking = get_booking(stay.booking_id)
    booking_status, can_check_in, block_reason = _evaluate_checkin_eligibility(stay, booking)
    if not can_check_in:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=block_reason or f"Cannot check in stay in status {stay.status.value} (booking {booking_status})",
        )

    remaining_room_balance = max(0, int(booking["total_amount"]) - int(booking["paid_amount"]))
    if remaining_room_balance > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Booking has unpaid balance ({remaining_room_balance} VND); collect BALANCE payment before check-in",
        )

    update_physical_room_status(payload.physical_room_id, "OCCUPIED", expected_hotel_id=stay.hotel_id)

    now = datetime.now(timezone.utc)
    stay.current_physical_room_id = payload.physical_room_id
    stay.actual_check_in_at = now
    stay.status = StayStatus.CHECKED_IN
    stay.handled_by_staff_id = actor.user_id
    stay.incidental_deposit_amount = payload.incidental_deposit_amount
    stay.deposit_status = DepositStatus.HELD if payload.incidental_deposit_amount > 0 else DepositStatus.NONE

    for g in payload.guests:
        db.add(
            StayGuest(
                stay_id=stay.stay_id,
                full_name=g.full_name,
                id_document_type=g.id_document_type,
                id_document_encrypted=encrypt_document_number(g.id_document_number),
                id_document_masked=mask_document_number(g.id_document_number),
                nationality=g.nationality,
                is_primary_guest=g.is_primary_guest,
                residence_declared_at=now,
            )
        )

    db.add(
        StayRoomAssignment(
            stay_id=stay.stay_id,
            physical_room_id=payload.physical_room_id,
            assigned_from=now,
            reason=RoomAssignmentReason.INITIAL,
        )
    )
    _ensure_initial_folio_items(db, stay, booking, actor.user_id)
    db.commit()
    db.refresh(stay)

    mark_booking_checked_in(stay.booking_id)
    booking["status"] = "CHECKED_IN"
    return _build_stay_response(db, stay, booking=booking)


def move_stay_room(
    db: Session,
    stay_id: uuid.UUID,
    actor: AuthUser,
    payload: StayMoveRoomRequest,
) -> StayResponse:
    stay = _get_stay_or_404(db, stay_id)
    _ensure_stay_access(stay, actor)
    if stay.status != StayStatus.CHECKED_IN:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Room moves are only valid while CHECKED_IN")

    old_room_id = stay.current_physical_room_id
    update_physical_room_status(payload.new_physical_room_id, "OCCUPIED", expected_hotel_id=stay.hotel_id)
    if old_room_id is not None and old_room_id != payload.new_physical_room_id:
        update_physical_room_status(old_room_id, payload.old_room_status, expected_hotel_id=stay.hotel_id)

    now = datetime.now(timezone.utc)
    open_assignment = db.scalar(
        select(StayRoomAssignment).where(
            StayRoomAssignment.stay_id == stay.stay_id,
            StayRoomAssignment.assigned_to.is_(None),
        )
    )
    if open_assignment is not None:
        open_assignment.assigned_to = now

    stay.current_physical_room_id = payload.new_physical_room_id
    db.add(
        StayRoomAssignment(
            stay_id=stay.stay_id,
            physical_room_id=payload.new_physical_room_id,
            assigned_from=now,
            reason=payload.reason,
        )
    )
    db.commit()
    db.refresh(stay)
    return _build_stay_response(db, stay)


def _recompute_folio_balance(db: Session, stay: Stay) -> None:
    items = list(db.scalars(select(FolioItem).where(FolioItem.stay_id == stay.stay_id)))
    stay.folio_balance_due = max(0, sum(item.amount for item in items))


def add_folio_item(
    db: Session,
    stay_id: uuid.UUID,
    actor: AuthUser,
    payload: FolioItemCreateRequest,
) -> StayResponse:
    stay = _get_stay_or_404(db, stay_id)
    _ensure_stay_access(stay, actor)
    if stay.status != StayStatus.CHECKED_IN:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Folio is only editable while CHECKED_IN")

    payment_id: uuid.UUID | None = None
    if payload.item_type == FolioItemType.ADJUSTMENT:
        if payload.amount >= 0:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="ADJUSTMENT entries must use a negative amount",
            )
        if not payload.description.strip():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="ADJUSTMENT entries require an audit reason",
            )
        signed_amount = payload.amount
    elif payload.item_type in (FolioItemType.PAYMENT, FolioItemType.ONLINE_PAYMENT):
        if payload.amount <= 0:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="PAYMENT amount must be positive")
        signed_amount = -payload.amount
        if payload.record_payment:
            pay = create_extra_charge_payment(stay.booking_id, stay.hotel_id, payload.amount, payload.gateway)
            payment_id = uuid.UUID(pay["payment_id"])
    else:
        if payload.amount <= 0:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Charge amount must be positive")
        signed_amount = payload.amount

    db.add(
        FolioItem(
            stay_id=stay.stay_id,
            item_type=payload.item_type,
            description=payload.description,
            amount=signed_amount,
            payment_id=payment_id,
            created_by_staff_id=actor.user_id,
        )
    )
    db.flush()
    _recompute_folio_balance(db, stay)
    db.commit()
    db.refresh(stay)
    return _build_stay_response(db, stay)


def list_folio_items(db: Session, stay_id: uuid.UUID, actor: AuthUser) -> list[FolioItem]:
    stay = _get_stay_or_404(db, stay_id)
    _ensure_stay_access(stay, actor)
    return list(
        db.scalars(select(FolioItem).where(FolioItem.stay_id == stay.stay_id).order_by(FolioItem.created_at.asc()))
    )


def settle_incidental_deposit(
    db: Session,
    stay_id: uuid.UUID,
    actor: AuthUser,
    payload: SettleDepositRequest,
) -> StayResponse:
    stay = _get_stay_or_404(db, stay_id)
    _ensure_stay_access(stay, actor)
    if stay.deposit_status != DepositStatus.HELD:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="No HELD incidental deposit to settle")

    if payload.action == "REFUND":
        stay.deposit_status = DepositStatus.REFUNDED
    else:
        if payload.deducted_amount > stay.incidental_deposit_amount:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="deducted_amount exceeds held deposit",
            )
        if payload.deducted_amount > 0:
            pay = create_extra_charge_payment(stay.booking_id, stay.hotel_id, payload.deducted_amount, "CASH")
            db.add(
                FolioItem(
                    stay_id=stay.stay_id,
                    item_type=FolioItemType.PAYMENT,
                    description="Deducted from incidental deposit",
                    amount=-payload.deducted_amount,
                    payment_id=uuid.UUID(pay["payment_id"]),
                    created_by_staff_id=actor.user_id,
                )
            )
            db.flush()
            _recompute_folio_balance(db, stay)
        stay.deposit_status = DepositStatus.DEDUCTED

    db.commit()
    db.refresh(stay)
    return _build_stay_response(db, stay)


def _parse_hhmm(value: str, fallback: time) -> time:
    try:
        parts = value.strip().split(":")
        h = int(parts[0])
        m = int(parts[1]) if len(parts) > 1 else 0
        if h >= 24:
            return time(23, 59, 59)
        return time(h, m)
    except (ValueError, IndexError):
        return fallback


def calculate_late_checkout_fee(
    booking: dict,
    stay: Stay,
    now_vn: datetime | None = None,
) -> tuple[int, str | None]:
    raw_checkout = booking.get("check_out_date")
    items = booking.get("items") or []
    if not raw_checkout or not items:
        return 0, None

    check_out_date = date.fromisoformat(str(raw_checkout))
    matching_item = next((i for i in items if i.get("item_id") == str(stay.booking_item_id)), items[0])
    policy = matching_item.get("policy_snapshot_json") or {}
    unit_price = int(matching_item.get("unit_price_snapshot") or 0)
    if unit_price <= 0:
        return 0, None

    std_checkout_time = _parse_hhmm(str(policy.get("check_out_time") or "12:00"), time(12, 0))
    ref_vn = now_vn.astimezone(VN_TZ) if now_vn is not None else datetime.now(VN_TZ)

    if ref_vn.date() < check_out_date:
        return 0, None

    late_policy = policy.get("late_checkout_policy_json") or {}
    tiers = late_policy.get("tiers") if isinstance(late_policy, dict) else None
    if not tiers:
        tiers = [
            {"from": "12:00", "to": "15:00", "rate": 0.30},
            {"from": "15:00", "to": "18:00", "rate": 0.50},
            {"from": "18:00", "to": "24:00", "rate": 1.00},
        ]

    if ref_vn.date() > check_out_date:
        max_rate = max(Decimal(str(t.get("rate", 1.0))) for t in tiers)
        fee = _round_vnd(Decimal(unit_price) * max_rate)
        return fee, f"Late check-out beyond {check_out_date.isoformat()} ({int(max_rate * 100)}% of 1 night)"

    cur_time = ref_vn.time()
    if cur_time <= std_checkout_time:
        return 0, None

    matched_rate = Decimal("0")
    matched_label = ""
    for tier in tiers:
        t_from = _parse_hhmm(str(tier.get("from", "12:00")), std_checkout_time)
        t_to = _parse_hhmm(str(tier.get("to", "24:00")), time(23, 59, 59))
        if t_from <= cur_time <= t_to:
            matched_rate = Decimal(str(tier.get("rate", 0)))
            matched_label = f"{tier.get('from')}-{tier.get('to')}"
            break

    if matched_rate <= 0:
        last_tier = tiers[-1]
        if cur_time > _parse_hhmm(str(last_tier.get("from", "18:00")), time(18, 0)):
            matched_rate = Decimal(str(last_tier.get("rate", 1.0)))
            matched_label = f"after {last_tier.get('from')}"

    if matched_rate <= 0:
        return 0, None

    fee = _round_vnd(Decimal(unit_price) * matched_rate)
    return fee, f"Late check-out fee ({matched_label}, {int(matched_rate * 100)}% of nightly rate)"


def get_checkout_preview(
    db: Session,
    stay_id: uuid.UUID,
    actor: AuthUser,
    now_vn: datetime | None = None,
) -> CheckoutPreviewResponse:
    stay = _get_stay_or_404(db, stay_id)
    _ensure_stay_access(stay, actor)
    booking = get_booking(stay.booking_id)

    has_late_item = (
        db.scalar(
            select(FolioItem).where(
                FolioItem.stay_id == stay.stay_id,
                FolioItem.item_type == FolioItemType.LATE_CHECKOUT,
            )
        )
        is not None
    )
    late_fee = 0
    late_reason = None
    if not has_late_item and stay.status == StayStatus.CHECKED_IN:
        late_fee, late_reason = calculate_late_checkout_fee(booking, stay, now_vn=now_vn)

    total_due = stay.folio_balance_due + late_fee
    block_reasons: list[str] = []
    if stay.status != StayStatus.CHECKED_IN:
        block_reasons.append(f"Stay status is {stay.status.value}")
    if total_due > 0:
        block_reasons.append(f"Unpaid folio balance: {total_due} VND")
    if stay.deposit_status == DepositStatus.HELD:
        block_reasons.append("Incidental deposit is still HELD")

    return CheckoutPreviewResponse(
        stay_id=stay.stay_id,
        folio_balance_due=stay.folio_balance_due,
        deposit_status=stay.deposit_status,
        incidental_deposit_amount=stay.incidental_deposit_amount,
        calculated_late_checkout_fee=late_fee,
        late_checkout_reason=late_reason,
        total_due_with_late_fee=total_due,
        can_checkout=len(block_reasons) == 0,
        block_reasons=block_reasons,
    )


def checkout_stay(
    db: Session,
    stay_id: uuid.UUID,
    actor: AuthUser,
    payload: CheckOutRequest | None = None,
    now_vn: datetime | None = None,
) -> StayResponse:
    stay = _get_stay_or_404(db, stay_id)
    _ensure_stay_access(stay, actor)
    if stay.status != StayStatus.CHECKED_IN:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot check out stay in status {stay.status.value}",
        )

    waive = payload.waive_late_fee if payload else False
    has_late_item = (
        db.scalar(
            select(FolioItem).where(
                FolioItem.stay_id == stay.stay_id,
                FolioItem.item_type == FolioItemType.LATE_CHECKOUT,
            )
        )
        is not None
    )
    if not has_late_item and not waive:
        try:
            booking = get_booking(stay.booking_id)
        except HTTPException:
            booking = {}
        late_fee, late_reason = calculate_late_checkout_fee(booking, stay, now_vn=now_vn)
        if late_fee > 0:
            db.add(
                FolioItem(
                    stay_id=stay.stay_id,
                    item_type=FolioItemType.LATE_CHECKOUT,
                    description=late_reason or "Late check-out fee",
                    amount=late_fee,
                    created_by_staff_id=actor.user_id,
                )
            )
            db.flush()
            _recompute_folio_balance(db, stay)
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Late check-out fee ({late_fee} VND) posted to folio; settle balance before check-out",
            )

    if stay.folio_balance_due > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Folio has unpaid balance ({stay.folio_balance_due} VND)",
        )
    if stay.deposit_status == DepositStatus.HELD:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Incidental deposit must be settled (REFUND or DEDUCT) before check-out",
        )

    now = datetime.now(timezone.utc)
    if stay.current_physical_room_id is not None:
        update_physical_room_status(stay.current_physical_room_id, "CLEANING", expected_hotel_id=stay.hotel_id)

    open_assignment = db.scalar(
        select(StayRoomAssignment).where(
            StayRoomAssignment.stay_id == stay.stay_id,
            StayRoomAssignment.assigned_to.is_(None),
        )
    )
    if open_assignment is not None:
        open_assignment.assigned_to = now

    stay.folio_status = FolioStatus.SETTLED
    stay.status = StayStatus.CHECKED_OUT
    stay.actual_check_out_at = now
    db.commit()
    db.refresh(stay)

    all_booking_stays = list(db.scalars(select(Stay).where(Stay.booking_id == stay.booking_id)))
    if all_booking_stays and all(s.status == StayStatus.CHECKED_OUT for s in all_booking_stays):
        complete_booking(stay.booking_id)

    return _build_stay_response(db, stay)


def list_stays_by_booking_internal(db: Session, booking_id: uuid.UUID) -> list[StayResponse]:
    stays = list(db.scalars(select(Stay).where(Stay.booking_id == booking_id).order_by(Stay.created_at.asc())))
    return [_build_stay_response(db, s) for s in stays]


def invalidate_stays_for_booking(
    db: Session,
    booking_id: uuid.UUID,
    reason_status: str = "CANCELLED",
) -> list[StayResponse]:
    stays = list(db.scalars(select(Stay).where(Stay.booking_id == booking_id)))
    for s in stays:
        if s.status in (StayStatus.CHECKED_IN, StayStatus.CHECKED_OUT):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot invalidate stay: guest has already checked in",
            )

    now = datetime.now(timezone.utc)
    target = StayStatus(reason_status)
    for s in stays:
        if s.status == StayStatus.WAITING:
            s.status = target
        s.is_qr_valid = False
        s.qr_invalidated_at = now
        s.cancelled_at = now
    db.commit()
    for s in stays:
        db.refresh(s)
    return [_build_stay_response(db, s) for s in stays]


INACTIVE_RACK_BOOKING_STATUSES = {"CANCELLED", "EXPIRED", "NO_SHOW", "OVERPAID_CONFLICT"}


def _natural_room_sort_key(room_number: str) -> tuple:
    parts = re.split(r"(\d+)", str(room_number or ""))
    return tuple((0, int(p)) if p.isdigit() else (1, p.lower()) for p in parts)


def _resolve_staff_hotel_id(actor: AuthUser, requested_hotel_id: uuid.UUID | None = None) -> uuid.UUID:
    # BR-15: HOTEL_STAFF must always use hotel_id from their server-verified JWT.
    if actor.role == "HOTEL_STAFF":
        if actor.hotel_id is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Staff account has no assigned hotel")
        return actor.hotel_id

    if actor.role == "HOTEL_PARTNER":
        owned_ids: list[uuid.UUID] = []
        if actor.hotel_id is not None:
            owned_ids.append(actor.hotel_id)
        for hotel in list_partner_hotels_internal(actor.user_id):
            try:
                hid = uuid.UUID(str(hotel["hotel_id"]))
                if hid not in owned_ids:
                    owned_ids.append(hid)
            except (KeyError, ValueError):
                continue
        if not owned_ids:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No hotels owned by partner")
        if requested_hotel_id is not None:
            if requested_hotel_id not in owned_ids:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this hotel")
            return requested_hotel_id
        return owned_ids[0]

    if actor.role == "ADMIN":
        target = requested_hotel_id or actor.hotel_id
        if target is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="hotel_id is required for Admin")
        return target

    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")


def _parse_iso_date(value: str | date | None) -> date | None:
    if value is None:
        return None
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def _primary_guest_names_by_stay(db: Session, stay_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not stay_ids:
        return {}
    guests = list(
        db.scalars(
            select(StayGuest)
            .where(StayGuest.stay_id.in_(stay_ids))
            .order_by(StayGuest.is_primary_guest.desc(), StayGuest.created_at.asc())
        )
    )
    result: dict[uuid.UUID, str] = {}
    for g in guests:
        result.setdefault(g.stay_id, g.full_name)
    return result


def _compute_staff_ops_summary(
    today_vn: date,
    rooms: list[dict],
    stays: list[Stay],
    bookings_by_id: dict[str, dict],
) -> StaffOpsSummary:
    total_rooms = len(rooms)
    available_rooms = sum(1 for r in rooms if r.get("status") == "AVAILABLE")
    occupied_rooms = sum(1 for r in rooms if r.get("status") == "OCCUPIED")
    cleaning_rooms = sum(1 for r in rooms if r.get("status") == "CLEANING")
    maintenance_rooms = sum(1 for r in rooms if r.get("status") == "MAINTENANCE")
    occupancy_pct = round((occupied_rooms / total_rooms) * 100.0, 1) if total_rooms > 0 else 0.0

    arrivals_today = 0
    departures_today = 0
    in_house_count = 0
    for s in stays:
        if s.status == StayStatus.CHECKED_IN:
            in_house_count += 1
        bk = bookings_by_id.get(str(s.booking_id))
        if not bk or bk.get("status") in INACTIVE_RACK_BOOKING_STATUSES:
            continue
        ci = _parse_iso_date(bk.get("check_in_date"))
        co = _parse_iso_date(bk.get("check_out_date"))
        if ci == today_vn and s.status in (StayStatus.WAITING, StayStatus.CHECKED_IN):
            arrivals_today += 1
        if co == today_vn and s.status in (StayStatus.CHECKED_IN, StayStatus.CHECKED_OUT):
            departures_today += 1

    return StaffOpsSummary(
        today=today_vn,
        arrivals_today=arrivals_today,
        departures_today=departures_today,
        in_house_count=in_house_count,
        total_rooms=total_rooms,
        available_rooms=available_rooms,
        occupied_rooms=occupied_rooms,
        cleaning_rooms=cleaning_rooms,
        maintenance_rooms=maintenance_rooms,
        occupancy_pct=occupancy_pct,
    )


def get_staff_floor_map(
    db: Session,
    actor: AuthUser,
    requested_hotel_id: uuid.UUID | None = None,
) -> FloorMapResponse:
    hotel_id = _resolve_staff_hotel_id(actor, requested_hotel_id)
    today_vn = datetime.now(VN_TZ).date()
    rooms = list_hotel_physical_rooms_internal(hotel_id)
    bookings = list_hotel_bookings_internal(hotel_id)
    bookings_by_id = {str(b["booking_id"]): b for b in bookings}

    stays = list(db.scalars(select(Stay).where(Stay.hotel_id == hotel_id).order_by(Stay.created_at.desc())))
    guest_names = _primary_guest_names_by_stay(db, [s.stay_id for s in stays if s.status == StayStatus.CHECKED_IN])
    summary = _compute_staff_ops_summary(today_vn, rooms, stays, bookings_by_id)

    active_by_room: dict[str, ActiveStaySummary] = {}
    for s in stays:
        if s.status != StayStatus.CHECKED_IN or s.current_physical_room_id is None:
            continue
        bk = bookings_by_id.get(str(s.booking_id))
        if not bk:
            continue
        ci = _parse_iso_date(bk.get("check_in_date")) or today_vn
        co = _parse_iso_date(bk.get("check_out_date")) or today_vn
        active_by_room.setdefault(
            str(s.current_physical_room_id),
            ActiveStaySummary(
                stay_id=s.stay_id,
                booking_id=s.booking_id,
                booking_code=bk.get("booking_code", str(s.booking_id)[:8]),
                guest_name=guest_names.get(s.stay_id) or bk.get("primary_guest_name") or "Guest",
                guest_phone=bk.get("primary_guest_phone"),
                check_in_date=ci,
                check_out_date=co,
                stay_status=s.status,
                booking_status=bk.get("status"),
                folio_balance_due=s.folio_balance_due,
                deposit_status=s.deposit_status,
                incidental_deposit_amount=s.incidental_deposit_amount,
                voucher_qr_code=s.voucher_qr_code,
            ),
        )

    grouped: dict[int | None, list[FloorMapRoom]] = {}
    for r in rooms:
        floor_val = r.get("floor")
        grouped.setdefault(floor_val, []).append(
            FloorMapRoom(
                physical_room_id=uuid.UUID(str(r["physical_room_id"])),
                room_type_id=uuid.UUID(str(r["room_type_id"])),
                room_type_name=r.get("room_type_name", ""),
                room_number=r.get("room_number", ""),
                floor=floor_val,
                is_near_elevator=bool(r.get("is_near_elevator")),
                status=r.get("status", "AVAILABLE"),
                active_stay=active_by_room.get(str(r["physical_room_id"])),
            )
        )

    sorted_floors = sorted(grouped.keys(), key=lambda f: (f is None, f if f is not None else 0))
    floor_groups = []
    for fl in sorted_floors:
        fl_rooms = sorted(grouped[fl], key=lambda rm: _natural_room_sort_key(rm.room_number))
        floor_groups.append(
            FloorGroup(
                floor=fl,
                label=f"Floor {fl}" if fl is not None else "Unassigned",
                rooms=fl_rooms,
            )
        )

    return FloorMapResponse(hotel_id=hotel_id, summary=summary, floors=floor_groups)


def get_staff_room_rack(
    db: Session,
    actor: AuthUser,
    start_date: date | None = None,
    days: int = 14,
    requested_hotel_id: uuid.UUID | None = None,
) -> RoomRackResponse:
    hotel_id = _resolve_staff_hotel_id(actor, requested_hotel_id)
    today_vn = datetime.now(VN_TZ).date()
    eff_start = start_date or today_vn
    eff_days = max(1, min(days, 31))
    eff_end = eff_start + timedelta(days=eff_days)
    dates = [eff_start + timedelta(days=i) for i in range(eff_days)]

    query_start = min(eff_start, today_vn)
    query_end = max(eff_end, today_vn + timedelta(days=1))

    rooms = list_hotel_physical_rooms_internal(hotel_id)
    bookings = list_hotel_bookings_internal(hotel_id, start_date=query_start, end_date=query_end)
    bookings_by_id = {str(b["booking_id"]): b for b in bookings}

    stays = list(db.scalars(select(Stay).where(Stay.hotel_id == hotel_id).order_by(Stay.created_at.asc())))
    guest_names = _primary_guest_names_by_stay(db, [s.stay_id for s in stays])
    summary = _compute_staff_ops_summary(today_vn, rooms, stays, bookings_by_id)

    rooms_by_id = {str(r["physical_room_id"]): r for r in rooms}
    blocks_by_room: dict[str, list[RoomRackBlock]] = {}
    unassigned_stays: list[UnassignedStayItem] = []

    for s in stays:
        bk = bookings_by_id.get(str(s.booking_id))
        if not bk or bk.get("status") in INACTIVE_RACK_BOOKING_STATUSES:
            continue
        ci = _parse_iso_date(bk.get("check_in_date"))
        co = _parse_iso_date(bk.get("check_out_date"))
        if ci is None or co is None or not (ci < eff_end and co > eff_start):
            continue

        guest_name = guest_names.get(s.stay_id) or bk.get("primary_guest_name") or "Guest"
        if s.current_physical_room_id is not None and str(s.current_physical_room_id) in rooms_by_id:
            rm = rooms_by_id[str(s.current_physical_room_id)]
            blocks_by_room.setdefault(str(s.current_physical_room_id), []).append(
                RoomRackBlock(
                    stay_id=s.stay_id,
                    booking_id=s.booking_id,
                    booking_code=bk.get("booking_code", str(s.booking_id)[:8]),
                    physical_room_id=s.current_physical_room_id,
                    room_type_id=uuid.UUID(str(rm["room_type_id"])),
                    guest_name=guest_name,
                    guest_phone=bk.get("primary_guest_phone"),
                    check_in_date=ci,
                    check_out_date=co,
                    stay_status=s.status,
                    booking_status=bk.get("status"),
                    folio_balance_due=s.folio_balance_due,
                    deposit_status=s.deposit_status,
                    incidental_deposit_amount=s.incidental_deposit_amount,
                    voucher_qr_code=s.voucher_qr_code,
                )
            )
        elif s.status == StayStatus.WAITING and s.is_qr_valid:
            matched_rt_id: uuid.UUID | None = None
            for item in bk.get("items") or []:
                if str(item.get("item_id")) == str(s.booking_item_id):
                    matched_rt_id = uuid.UUID(str(item["room_type_id"]))
                    break
            unassigned_stays.append(
                UnassignedStayItem(
                    stay_id=s.stay_id,
                    booking_id=s.booking_id,
                    booking_code=bk.get("booking_code", str(s.booking_id)[:8]),
                    room_type_id=matched_rt_id,
                    guest_name=guest_name,
                    guest_phone=bk.get("primary_guest_phone"),
                    check_in_date=ci,
                    check_out_date=co,
                    booking_status=bk.get("status"),
                    voucher_qr_code=s.voucher_qr_code,
                )
            )

    grouped_types: dict[str, dict] = {}
    for r in rooms:
        rt_id_str = str(r["room_type_id"])
        group = grouped_types.setdefault(
            rt_id_str,
            {
                "room_type_id": uuid.UUID(rt_id_str),
                "room_type_name": r.get("room_type_name", ""),
                "base_price": int(r.get("base_price") or 0),
                "rooms": [],
            },
        )
        pr_blocks = sorted(
            blocks_by_room.get(str(r["physical_room_id"]), []),
            key=lambda blk: (blk.check_in_date, blk.check_out_date),
        )
        group["rooms"].append(
            RoomRackRoomRow(
                physical_room_id=uuid.UUID(str(r["physical_room_id"])),
                room_type_id=uuid.UUID(rt_id_str),
                room_type_name=r.get("room_type_name", ""),
                room_number=r.get("room_number", ""),
                floor=r.get("floor"),
                is_near_elevator=bool(r.get("is_near_elevator")),
                status=r.get("status", "AVAILABLE"),
                blocks=pr_blocks,
            )
        )

    type_groups = []
    for grp in sorted(grouped_types.values(), key=lambda g: g["room_type_name"].lower()):
        grp["rooms"].sort(key=lambda rm: _natural_room_sort_key(rm.room_number))
        type_groups.append(RoomRackTypeGroup(**grp))

    return RoomRackResponse(
        hotel_id=hotel_id,
        start_date=eff_start,
        end_date=eff_end,
        days=eff_days,
        dates=dates,
        summary=summary,
        room_type_groups=type_groups,
        unassigned_stays=unassigned_stays,
    )
