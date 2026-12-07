import uuid

from fastapi import APIRouter, Body, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import FolioItem
from app.schemas import (
    CheckOutRequest,
    CheckoutPreviewResponse,
    FolioItemCreateRequest,
    FolioItemResponse,
    SettleDepositRequest,
    StayCheckInRequest,
    StayGuestInput,
    StayMoveRoomRequest,
    StayResponse,
)
from app.security import AuthUser, require_roles
from app.services import (
    add_folio_item,
    add_stay_guest,
    checkin_stay,
    checkout_stay,
    get_checkout_preview,
    get_stay_by_qr,
    get_stay_detail,
    list_folio_items,
    list_stays,
    move_stay_room,
    settle_incidental_deposit,
)

router = APIRouter(prefix="/api/v1/stays", tags=["stays"])
staff_dep = require_roles("HOTEL_STAFF", "HOTEL_PARTNER", "ADMIN")


@router.get("", response_model=list[StayResponse])
def list_stays_endpoint(
    hotel_id: uuid.UUID | None = None,
    actor: AuthUser = Depends(staff_dep),
    db: Session = Depends(get_db),
) -> list[StayResponse]:
    return list_stays(db, actor, hotel_id)


@router.get("/by-qr/{qr_code}", response_model=StayResponse)
def get_stay_by_qr_endpoint(
    qr_code: str,
    actor: AuthUser = Depends(staff_dep),
    db: Session = Depends(get_db),
) -> StayResponse:
    return get_stay_by_qr(db, qr_code, actor)


@router.get("/{stay_id}", response_model=StayResponse)
def get_stay_endpoint(
    stay_id: uuid.UUID,
    actor: AuthUser = Depends(staff_dep),
    db: Session = Depends(get_db),
) -> StayResponse:
    return get_stay_detail(db, stay_id, actor)


@router.post("/{stay_id}/check-in", response_model=StayResponse)
def checkin_stay_endpoint(
    stay_id: uuid.UUID,
    payload: StayCheckInRequest,
    actor: AuthUser = Depends(staff_dep),
    db: Session = Depends(get_db),
) -> StayResponse:
    return checkin_stay(db, stay_id, actor, payload)


@router.post("/{stay_id}/guests", response_model=StayResponse)
def add_stay_guest_endpoint(
    stay_id: uuid.UUID,
    payload: StayGuestInput,
    actor: AuthUser = Depends(staff_dep),
    db: Session = Depends(get_db),
) -> StayResponse:
    return add_stay_guest(db, stay_id, actor, payload)


@router.post("/{stay_id}/move-room", response_model=StayResponse)
def move_room_endpoint(
    stay_id: uuid.UUID,
    payload: StayMoveRoomRequest,
    actor: AuthUser = Depends(staff_dep),
    db: Session = Depends(get_db),
) -> StayResponse:
    return move_stay_room(db, stay_id, actor, payload)


@router.post("/{stay_id}/folio-items", response_model=StayResponse)
def add_folio_item_endpoint(
    stay_id: uuid.UUID,
    payload: FolioItemCreateRequest,
    actor: AuthUser = Depends(staff_dep),
    db: Session = Depends(get_db),
) -> StayResponse:
    return add_folio_item(db, stay_id, actor, payload)


@router.get("/{stay_id}/folio-items", response_model=list[FolioItemResponse])
def list_folio_items_endpoint(
    stay_id: uuid.UUID,
    actor: AuthUser = Depends(staff_dep),
    db: Session = Depends(get_db),
) -> list[FolioItem]:
    return list_folio_items(db, stay_id, actor)


@router.post("/{stay_id}/settle-deposit", response_model=StayResponse)
def settle_deposit_endpoint(
    stay_id: uuid.UUID,
    payload: SettleDepositRequest,
    actor: AuthUser = Depends(staff_dep),
    db: Session = Depends(get_db),
) -> StayResponse:
    return settle_incidental_deposit(db, stay_id, actor, payload)


@router.get("/{stay_id}/checkout-preview", response_model=CheckoutPreviewResponse)
def checkout_preview_endpoint(
    stay_id: uuid.UUID,
    actor: AuthUser = Depends(staff_dep),
    db: Session = Depends(get_db),
) -> CheckoutPreviewResponse:
    return get_checkout_preview(db, stay_id, actor)


@router.post("/{stay_id}/check-out", response_model=StayResponse)
def checkout_stay_endpoint(
    stay_id: uuid.UUID,
    payload: CheckOutRequest | None = Body(default=None),
    actor: AuthUser = Depends(staff_dep),
    db: Session = Depends(get_db),
) -> StayResponse:
    return checkout_stay(db, stay_id, actor, payload=payload)
