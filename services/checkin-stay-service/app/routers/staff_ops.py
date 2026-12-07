import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import ResidencyExportLog
from app.schemas import (
    DailyOperationsResponse,
    FloorMapResponse,
    GuestProfileDirectoryResponse,
    ResidencyExportLogResponse,
    ResidencyExportPreviewResponse,
    RoomRackResponse,
)
from app.security import AuthUser, require_roles
from app.services import (
    generate_residency_export,
    get_staff_daily_operations,
    get_staff_floor_map,
    get_staff_room_rack,
    list_residency_export_history,
    list_staff_guest_profiles,
    preview_residency_export,
)

router = APIRouter(prefix="/api/v1/staff", tags=["staff-ops"])
staff_dep = require_roles("HOTEL_STAFF", "HOTEL_PARTNER", "ADMIN")


@router.get("/floor-map", response_model=FloorMapResponse)
def staff_floor_map_endpoint(
    hotel_id: uuid.UUID | None = None,
    actor: AuthUser = Depends(staff_dep),
    db: Session = Depends(get_db),
) -> FloorMapResponse:
    return get_staff_floor_map(db, actor, requested_hotel_id=hotel_id)


@router.get("/room-rack", response_model=RoomRackResponse)
def staff_room_rack_endpoint(
    start_date: date | None = None,
    days: int = Query(default=14, ge=1, le=31),
    hotel_id: uuid.UUID | None = None,
    actor: AuthUser = Depends(staff_dep),
    db: Session = Depends(get_db),
) -> RoomRackResponse:
    return get_staff_room_rack(
        db,
        actor,
        start_date=start_date,
        days=days,
        requested_hotel_id=hotel_id,
    )


@router.get("/residency-export/preview", response_model=ResidencyExportPreviewResponse)
def staff_residency_export_preview_endpoint(
    date_filter: date | None = Query(default=None, alias="date"),
    from_date: date | None = None,
    to_date: date | None = None,
    include_declared: bool = False,
    hotel_id: uuid.UUID | None = None,
    actor: AuthUser = Depends(staff_dep),
    db: Session = Depends(get_db),
) -> ResidencyExportPreviewResponse:
    return preview_residency_export(
        db,
        actor,
        target_date=date_filter,
        from_date=from_date,
        to_date=to_date,
        include_declared=include_declared,
        requested_hotel_id=hotel_id,
    )


@router.get("/residency-export/history", response_model=list[ResidencyExportLogResponse])
def staff_residency_export_history_endpoint(
    limit: int = Query(default=20, ge=1, le=100),
    hotel_id: uuid.UUID | None = None,
    actor: AuthUser = Depends(staff_dep),
    db: Session = Depends(get_db),
) -> list[ResidencyExportLog]:
    return list_residency_export_history(db, actor, limit=limit, requested_hotel_id=hotel_id)


@router.get("/residency-export")
def staff_residency_export_download_endpoint(
    format: str = Query(default="csv"),
    date_filter: date | None = Query(default=None, alias="date"),
    from_date: date | None = None,
    to_date: date | None = None,
    include_declared: bool = False,
    hotel_id: uuid.UUID | None = None,
    actor: AuthUser = Depends(staff_dep),
    db: Session = Depends(get_db),
) -> Response:
    content, media_type, filename = generate_residency_export(
        db,
        actor,
        file_format=format,
        target_date=date_filter,
        from_date=from_date,
        to_date=to_date,
        include_declared=include_declared,
        requested_hotel_id=hotel_id,
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/guest-profiles", response_model=GuestProfileDirectoryResponse)
def staff_guest_profiles_endpoint(
    search: str | None = None,
    hotel_id: uuid.UUID | None = None,
    actor: AuthUser = Depends(staff_dep),
    db: Session = Depends(get_db),
) -> GuestProfileDirectoryResponse:
    return list_staff_guest_profiles(
        db,
        actor,
        search=search,
        requested_hotel_id=hotel_id,
    )


@router.get("/daily-operations", response_model=DailyOperationsResponse)
def staff_daily_operations_endpoint(
    target_date: date | None = Query(default=None, alias="date"),
    hotel_id: uuid.UUID | None = None,
    actor: AuthUser = Depends(staff_dep),
    db: Session = Depends(get_db),
) -> DailyOperationsResponse:
    return get_staff_daily_operations(
        db,
        actor,
        target_date=target_date,
        requested_hotel_id=hotel_id,
    )
