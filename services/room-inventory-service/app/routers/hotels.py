import uuid

from fastapi import APIRouter, Depends, File, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Hotel
from app.schemas import (
    HotelCommissionUpdateRequest,
    HotelCreateRequest,
    HotelResponse,
    HotelStatusUpdateRequest,
    HotelUpdateRequest,
)
from app.security import AuthUser, get_optional_user, require_roles
from app.services import (
    admin_update_hotel_commission,
    admin_update_hotel_status,
    create_hotel,
    delete_hotel_image,
    get_hotel_detail,
    get_hotel_image_path,
    list_my_hotels,
    list_public_hotels,
    update_hotel,
    upload_hotel_image,
)

router = APIRouter(tags=["hotels"])
partner_or_admin_dep = require_roles("HOTEL_PARTNER", "ADMIN")
admin_dep = require_roles("ADMIN")


@router.post("/api/v1/hotels", response_model=HotelResponse, status_code=status.HTTP_201_CREATED)
def create_hotel_endpoint(
    payload: HotelCreateRequest,
    actor: AuthUser = Depends(partner_or_admin_dep),
    db: Session = Depends(get_db),
) -> Hotel:
    return create_hotel(db, actor, payload)


@router.get("/api/v1/hotels", response_model=list[HotelResponse])
def list_hotels_endpoint(city: str | None = None, db: Session = Depends(get_db)) -> list[Hotel]:
    return list_public_hotels(db, city)


@router.get("/api/v1/hotels/mine", response_model=list[HotelResponse])
def list_my_hotels_endpoint(
    actor: AuthUser = Depends(partner_or_admin_dep),
    db: Session = Depends(get_db),
) -> list[Hotel]:
    return list_my_hotels(db, actor)


@router.get("/api/v1/hotels/{hotel_id}", response_model=HotelResponse)
def get_hotel_endpoint(
    hotel_id: uuid.UUID,
    actor: AuthUser | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> Hotel:
    return get_hotel_detail(db, hotel_id, actor)


@router.patch("/api/v1/hotels/{hotel_id}", response_model=HotelResponse)
def update_hotel_endpoint(
    hotel_id: uuid.UUID,
    payload: HotelUpdateRequest,
    actor: AuthUser = Depends(partner_or_admin_dep),
    db: Session = Depends(get_db),
) -> Hotel:
    return update_hotel(db, hotel_id, actor, payload)


@router.patch(
    "/api/v1/admin/hotels/{hotel_id}/status",
    response_model=HotelResponse,
    dependencies=[Depends(admin_dep)],
)
def admin_update_hotel_status_endpoint(
    hotel_id: uuid.UUID,
    payload: HotelStatusUpdateRequest,
    db: Session = Depends(get_db),
) -> Hotel:
    return admin_update_hotel_status(db, hotel_id, payload)


@router.patch(
    "/api/v1/admin/hotels/{hotel_id}/commission",
    response_model=HotelResponse,
    dependencies=[Depends(admin_dep)],
)
def admin_update_hotel_commission_endpoint(
    hotel_id: uuid.UUID,
    payload: HotelCommissionUpdateRequest,
    db: Session = Depends(get_db),
) -> Hotel:
    return admin_update_hotel_commission(db, hotel_id, payload)


@router.post("/api/v1/hotels/{hotel_id}/images", response_model=HotelResponse, status_code=status.HTTP_201_CREATED)
def upload_hotel_image_endpoint(
    hotel_id: uuid.UUID,
    file: UploadFile = File(...),
    actor: AuthUser = Depends(partner_or_admin_dep),
    db: Session = Depends(get_db),
) -> Hotel:
    return upload_hotel_image(db, hotel_id, actor, file)


@router.get("/api/v1/hotels/{hotel_id}/images/{filename}")
def get_hotel_image_endpoint(hotel_id: uuid.UUID, filename: str) -> FileResponse:
    path = get_hotel_image_path(hotel_id, filename)
    return FileResponse(path, headers={"Cache-Control": "public, max-age=86400"})


@router.delete("/api/v1/hotels/{hotel_id}/images/{filename}", response_model=HotelResponse)
def delete_hotel_image_endpoint(
    hotel_id: uuid.UUID,
    filename: str,
    actor: AuthUser = Depends(partner_or_admin_dep),
    db: Session = Depends(get_db),
) -> Hotel:
    return delete_hotel_image(db, hotel_id, actor, filename)
