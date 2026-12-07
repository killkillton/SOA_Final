import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import HotelService
from app.schemas import HotelServiceCreateRequest, HotelServiceResponse, HotelServiceUpdateRequest
from app.security import AuthUser, require_roles
from app.services import (
    create_partner_service,
    list_partner_services,
    list_staff_services,
    update_partner_service,
)

router = APIRouter(tags=["hotel_services"])
partner_dep = require_roles("HOTEL_PARTNER", "ADMIN")
staff_dep = require_roles("HOTEL_STAFF", "HOTEL_PARTNER", "ADMIN")


@router.get("/api/v1/partner/services", response_model=list[HotelServiceResponse])
def list_partner_services_endpoint(
    hotel_id: uuid.UUID | None = None,
    include_inactive: bool = Query(default=True),
    actor: AuthUser = Depends(partner_dep),
    db: Session = Depends(get_db),
) -> list[HotelService]:
    return list_partner_services(db, actor, hotel_id=hotel_id, include_inactive=include_inactive)


@router.post("/api/v1/partner/services", response_model=HotelServiceResponse, status_code=status.HTTP_201_CREATED)
def create_partner_service_endpoint(
    payload: HotelServiceCreateRequest,
    actor: AuthUser = Depends(partner_dep),
    db: Session = Depends(get_db),
) -> HotelService:
    return create_partner_service(db, actor, payload)


@router.patch("/api/v1/partner/services/{service_id}", response_model=HotelServiceResponse)
def update_partner_service_endpoint(
    service_id: uuid.UUID,
    payload: HotelServiceUpdateRequest,
    actor: AuthUser = Depends(partner_dep),
    db: Session = Depends(get_db),
) -> HotelService:
    return update_partner_service(db, service_id, actor, payload)


@router.get("/api/v1/staff/services", response_model=list[HotelServiceResponse])
def list_staff_services_endpoint(
    hotel_id: uuid.UUID | None = None,
    active_only: bool = Query(default=True),
    actor: AuthUser = Depends(staff_dep),
    db: Session = Depends(get_db),
) -> list[HotelService]:
    return list_staff_services(db, actor, hotel_id=hotel_id, active_only=active_only)
