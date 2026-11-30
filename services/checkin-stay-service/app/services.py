import secrets
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import (
    complete_booking,
    create_extra_charge_payment,
    get_booking,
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
    FolioItemCreateRequest,
    SettleDepositRequest,
    StayCheckInRequest,
    StayMoveRoomRequest,
    StayResponse,
)
from app.security import AuthUser


def _get_stay_or_404(db: Session, stay_id: uuid.UUID) -> Stay:
    stay = db.scalar(select(Stay).where(Stay.stay_id == stay_id))
    if stay is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stay not found")
    return stay


def _ensure_stay_access(stay: Stay, actor: AuthUser) -> None:
    if actor.role == "ADMIN":
        return
    if actor.hotel_id is None or actor.hotel_id != stay.hotel_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this hotel")


def _build_stay_response(db: Session, stay: Stay) -> StayResponse:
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
    resp = StayResponse.model_validate(stay)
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
    return _build_stay_response(db, stay)


def get_stay_by_qr(db: Session, qr_code: str, actor: AuthUser) -> StayResponse:
    stay = db.scalar(select(Stay).where(Stay.voucher_qr_code == qr_code))
    if stay is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Voucher QR not found")
    _ensure_stay_access(stay, actor)
    return _build_stay_response(db, stay)


def checkin_stay(
    db: Session,
    stay_id: uuid.UUID,
    actor: AuthUser,
    payload: StayCheckInRequest,
) -> StayResponse:
    stay = _get_stay_or_404(db, stay_id)
    _ensure_stay_access(stay, actor)
    if stay.status != StayStatus.WAITING:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot check in stay in status {stay.status.value}",
        )

    booking = get_booking(stay.booking_id)
    remaining_room_balance = max(0, int(booking["total_amount"]) - int(booking["paid_amount"]))
    if remaining_room_balance > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Booking has unpaid balance ({remaining_room_balance} VND); collect BALANCE payment before check-in",
        )

    update_physical_room_status(payload.physical_room_id, "OCCUPIED")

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
    db.commit()
    db.refresh(stay)
    return _build_stay_response(db, stay)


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
    update_physical_room_status(payload.new_physical_room_id, "OCCUPIED")
    if old_room_id is not None and old_room_id != payload.new_physical_room_id:
        update_physical_room_status(old_room_id, payload.old_room_status)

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
        signed_amount = payload.amount
    elif payload.item_type == FolioItemType.PAYMENT:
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


def checkout_stay(db: Session, stay_id: uuid.UUID, actor: AuthUser) -> StayResponse:
    stay = _get_stay_or_404(db, stay_id)
    _ensure_stay_access(stay, actor)
    if stay.status != StayStatus.CHECKED_IN:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot check out stay in status {stay.status.value}",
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
        update_physical_room_status(stay.current_physical_room_id, "CLEANING")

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
