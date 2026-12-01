import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Payment, PayoutBatch, Refund, RefundStatus
from app.schemas import (
    DisputeUpdateRequest,
    ManualRefundCompleteRequest,
    PaymentResponse,
    PayoutBatchResponse,
    PayoutConfirmTransferRequest,
    PayoutOtpRequest,
    PayoutOtpResponse,
    PayoutSettleRequest,
    RefundResponse,
)
from app.security import AuthUser, require_roles
from app.services import (
    admin_list_refunds,
    admin_manual_complete_refund,
    admin_retry_refund,
    confirm_payout_transfer,
    request_payout_otp,
    settle_partner_payout,
    toggle_payment_dispute,
)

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


@router.post("/payouts/{payout_id}/confirm-transfer", response_model=PayoutBatchResponse)
def confirm_payout_transfer_endpoint(
    payout_id: uuid.UUID,
    payload: PayoutConfirmTransferRequest,
    actor: AuthUser = Depends(admin_dep),
    db: Session = Depends(get_db),
) -> PayoutBatch:
    return confirm_payout_transfer(db, payout_id, actor, payload)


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


@router.get(
    "/refunds",
    response_model=list[RefundResponse],
    dependencies=[Depends(admin_dep)],
)
def list_refunds_endpoint(
    status: RefundStatus | None = None,
    booking_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
) -> list[Refund]:
    return admin_list_refunds(db, status_filter=status, booking_id=booking_id)


@router.post("/refunds/{refund_id}/retry", response_model=RefundResponse)
def retry_refund_endpoint(
    refund_id: uuid.UUID,
    actor: AuthUser = Depends(admin_dep),
    db: Session = Depends(get_db),
) -> Refund:
    return admin_retry_refund(db, refund_id, actor)


@router.post("/refunds/{refund_id}/manual-complete", response_model=RefundResponse)
def manual_complete_refund_endpoint(
    refund_id: uuid.UUID,
    payload: ManualRefundCompleteRequest,
    actor: AuthUser = Depends(admin_dep),
    db: Session = Depends(get_db),
) -> Refund:
    return admin_manual_complete_refund(db, refund_id, payload, actor)
