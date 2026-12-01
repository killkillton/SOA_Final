import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import VatInvoice
from app.schemas import VatInvoiceResponse, VatIssueRequest, VatRegisterRequest
from app.security import AuthUser, get_current_user, require_roles
from app.services import issue_vat_invoice, list_booking_vat_invoices, register_vat_invoice

router = APIRouter(prefix="/api/v1/vat-invoices", tags=["vat"])
staff_or_partner_or_admin = require_roles("HOTEL_STAFF", "HOTEL_PARTNER", "ADMIN")


@router.post("/register", response_model=VatInvoiceResponse, status_code=status.HTTP_201_CREATED)
def register_vat_endpoint(
    payload: VatRegisterRequest,
    actor: AuthUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> VatInvoice:
    return register_vat_invoice(db, actor, payload)


@router.post("/{invoice_id}/issue", response_model=VatInvoiceResponse)
def issue_vat_endpoint(
    invoice_id: uuid.UUID,
    payload: VatIssueRequest = VatIssueRequest(),
    actor: AuthUser = Depends(staff_or_partner_or_admin),
    db: Session = Depends(get_db),
) -> VatInvoice:
    return issue_vat_invoice(db, invoice_id, actor, payload)


@router.get("/booking/{booking_id}", response_model=list[VatInvoiceResponse])
def list_booking_vat_endpoint(
    booking_id: uuid.UUID,
    actor: AuthUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[VatInvoice]:
    return list_booking_vat_invoices(db, booking_id, actor)
