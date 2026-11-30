from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Payment, Refund
from app.schemas import (
    InternalExtraChargePaymentRequest,
    InternalRefundRequest,
    PaymentResponse,
    RefundResponse,
)
from app.security import verify_internal_api_key
from app.services import create_extra_charge_payment, create_refund_record

router = APIRouter(
    prefix="/api/v1/internal",
    tags=["internal"],
    dependencies=[Depends(verify_internal_api_key)],
)


@router.post("/payments/extra-charge", response_model=PaymentResponse, status_code=status.HTTP_201_CREATED)
def internal_extra_charge(
    payload: InternalExtraChargePaymentRequest,
    db: Session = Depends(get_db),
) -> Payment:
    return create_extra_charge_payment(db, payload)


@router.post("/refunds", response_model=RefundResponse, status_code=status.HTTP_201_CREATED)
def internal_refund(
    payload: InternalRefundRequest,
    db: Session = Depends(get_db),
) -> Refund:
    return create_refund_record(db, payload)
