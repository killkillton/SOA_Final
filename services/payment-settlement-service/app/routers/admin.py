import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Payment, PayoutBatch
from app.schemas import (
    DisputeUpdateRequest,
    PaymentResponse,
    PayoutBatchResponse,
    PayoutOtpRequest,
    PayoutOtpResponse,
    PayoutSettleRequest,
)
from app.security import AuthUser, require_roles
from app.services import request_payout_otp, settle_partner_payout, toggle_payment_dispute

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])
admin_dep = require_roles("ADMIN")


@router.patch(
    "/payments/{payment_id}/dispute",
    response_model=PaymentResponse,
    dependencies=[Depends(admin_dep)],
)
def dispute_payment_endpoint(
    payment_id: uuid.UUID,
    payload: DisputeUpdateRequest,
    db: Session = Depends(get_db),
) -> Payment:
    return toggle_payment_dispute(db, payment_id, payload)


@router.post("/payouts/otp", response_model=PayoutOtpResponse)
def payout_otp_endpoint(
    payload: PayoutOtpRequest,
    actor: AuthUser = Depends(admin_dep),
) -> PayoutOtpResponse:
    return request_payout_otp(actor, payload)


@router.post("/payouts/settle", response_model=PayoutBatchResponse)
def settle_payout_endpoint(
    payload: PayoutSettleRequest,
    actor: AuthUser = Depends(admin_dep),
    db: Session = Depends(get_db),
) -> PayoutBatch:
    return settle_partner_payout(db, actor, payload)


@router.get(
    "/payouts",
    response_model=list[PayoutBatchResponse],
    dependencies=[Depends(admin_dep)],
)
def list_payouts_endpoint(
    hotel_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
) -> list[PayoutBatch]:
    stmt = select(PayoutBatch)
    if hotel_id is not None:
        stmt = stmt.where(PayoutBatch.hotel_id == hotel_id)
    return list(db.scalars(stmt.order_by(PayoutBatch.created_at.desc())))
