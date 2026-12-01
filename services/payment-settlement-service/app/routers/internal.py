import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Payment, Refund, VatInvoice
from app.schemas import (
    CancelSettlementRequest,
    CancelSettlementResponse,
    InternalExtraChargePaymentRequest,
    InternalRefundRequest,
    InternalVatRegisterRequest,
    ModifySettlementRequest,
    PaymentResponse,
    RefundResponse,
    VatInvoiceResponse,
)
from app.security import verify_internal_api_key
from app.services import (
    create_extra_charge_payment,
    create_refund_record,
    process_cancellation_settlement,
    process_modification_settlement,
    register_vat_invoice_internal,
)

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


@router.post("/bookings/{booking_id}/cancel-settlement", response_model=CancelSettlementResponse)
def internal_cancel_settlement(
    booking_id: uuid.UUID,
    payload: CancelSettlementRequest,
    db: Session = Depends(get_db),
) -> CancelSettlementResponse:
    return process_cancellation_settlement(db, booking_id, payload)


@router.post("/bookings/{booking_id}/modify-settlement", response_model=CancelSettlementResponse)
def internal_modify_settlement(
    booking_id: uuid.UUID,
    payload: ModifySettlementRequest,
    db: Session = Depends(get_db),
) -> CancelSettlementResponse:
    return process_modification_settlement(db, booking_id, payload)


@router.post("/vat-invoices/register", response_model=VatInvoiceResponse, status_code=status.HTTP_201_CREATED)
def internal_register_vat(
    payload: InternalVatRegisterRequest,
    db: Session = Depends(get_db),
) -> VatInvoice:
    return register_vat_invoice_internal(db, payload)
