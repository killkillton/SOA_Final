import uuid
from datetime import date

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import PhysicalRoom, PhysicalRoomStatus, RatePlan, RoomInventoryCalendar, RoomType
from app.schemas import (
    CalendarDayResponse,
    CalendarUpsertRangeRequest,
    PhysicalRoomCreateRequest,
    PhysicalRoomResponse,
    PhysicalRoomStatusUpdateRequest,
    RatePlanCreateRequest,
    RatePlanResponse,
    RatePlanUpdateRequest,
    RoomTypeCreateRequest,
    RoomTypeResponse,
    RoomTypeUpdateRequest,
)
from app.security import AuthUser, get_optional_user, require_roles
from app.services import (
    create_physical_room,
    create_rate_plan,
    create_room_type,
    list_calendar_range,
    list_physical_rooms,
    list_rate_plans,
    list_room_types,
    update_physical_room_status,
    update_rate_plan,
    update_room_type,
    upsert_calendar_range,
)

router = APIRouter(tags=["rooms"])
partner_or_admin_dep = require_roles("HOTEL_PARTNER", "ADMIN")
staff_or_partner_or_admin_dep = require_roles("HOTEL_STAFF", "HOTEL_PARTNER", "ADMIN")


@router.post(
    "/api/v1/hotels/{hotel_id}/room-types",
    response_model=RoomTypeResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_room_type_endpoint(
    hotel_id: uuid.UUID,
    payload: RoomTypeCreateRequest,
    actor: AuthUser = Depends(partner_or_admin_dep),
    db: Session = Depends(get_db),
) -> RoomType:
    return create_room_type(db, hotel_id, actor, payload)


@router.get("/api/v1/hotels/{hotel_id}/room-types", response_model=list[RoomTypeResponse])
def list_room_types_endpoint(
    hotel_id: uuid.UUID,
    actor: AuthUser | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> list[RoomType]:
    return list_room_types(db, hotel_id, actor)


@router.patch("/api/v1/room-types/{room_type_id}", response_model=RoomTypeResponse)
def update_room_type_endpoint(
    room_type_id: uuid.UUID,
    payload: RoomTypeUpdateRequest,
    actor: AuthUser = Depends(partner_or_admin_dep),
    db: Session = Depends(get_db),
) -> RoomType:
    return update_room_type(db, room_type_id, actor, payload)


@router.post(
    "/api/v1/room-types/{room_type_id}/physical-rooms",
    response_model=PhysicalRoomResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_physical_room_endpoint(
    room_type_id: uuid.UUID,
    payload: PhysicalRoomCreateRequest,
    actor: AuthUser = Depends(partner_or_admin_dep),
    db: Session = Depends(get_db),
) -> PhysicalRoom:
    return create_physical_room(db, room_type_id, actor, payload)


@router.get("/api/v1/room-types/{room_type_id}/physical-rooms", response_model=list[PhysicalRoomResponse])
def list_physical_rooms_endpoint(
    room_type_id: uuid.UUID,
    status: PhysicalRoomStatus | None = None,
    is_near_elevator: bool | None = None,
    actor: AuthUser = Depends(staff_or_partner_or_admin_dep),
    db: Session = Depends(get_db),
) -> list[PhysicalRoom]:
    return list_physical_rooms(db, room_type_id, actor, status, is_near_elevator)


@router.patch("/api/v1/physical-rooms/{physical_room_id}/status", response_model=PhysicalRoomResponse)
def update_physical_room_status_endpoint(
    physical_room_id: uuid.UUID,
    payload: PhysicalRoomStatusUpdateRequest,
    actor: AuthUser = Depends(staff_or_partner_or_admin_dep),
    db: Session = Depends(get_db),
) -> PhysicalRoom:
    return update_physical_room_status(db, physical_room_id, actor, payload)


@router.post(
    "/api/v1/room-types/{room_type_id}/rate-plans",
    response_model=RatePlanResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_rate_plan_endpoint(
    room_type_id: uuid.UUID,
    payload: RatePlanCreateRequest,
    actor: AuthUser = Depends(partner_or_admin_dep),
    db: Session = Depends(get_db),
) -> RatePlan:
    return create_rate_plan(db, room_type_id, actor, payload)


@router.get("/api/v1/room-types/{room_type_id}/rate-plans", response_model=list[RatePlanResponse])
def list_rate_plans_endpoint(
    room_type_id: uuid.UUID,
    actor: AuthUser | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> list[RatePlan]:
    return list_rate_plans(db, room_type_id, actor)


@router.patch("/api/v1/rate-plans/{rate_plan_id}", response_model=RatePlanResponse)
def update_rate_plan_endpoint(
    rate_plan_id: uuid.UUID,
    payload: RatePlanUpdateRequest,
    actor: AuthUser = Depends(partner_or_admin_dep),
    db: Session = Depends(get_db),
) -> RatePlan:
    return update_rate_plan(db, rate_plan_id, actor, payload)


@router.put("/api/v1/room-types/{room_type_id}/calendar", response_model=list[CalendarDayResponse])
def upsert_calendar_endpoint(
    room_type_id: uuid.UUID,
    payload: CalendarUpsertRangeRequest,
    actor: AuthUser = Depends(partner_or_admin_dep),
    db: Session = Depends(get_db),
) -> list[RoomInventoryCalendar]:
    return upsert_calendar_range(db, room_type_id, actor, payload)


@router.get("/api/v1/room-types/{room_type_id}/calendar", response_model=list[CalendarDayResponse])
def list_calendar_endpoint(
    room_type_id: uuid.UUID,
    start_date: date,
    end_date: date,
    actor: AuthUser | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> list[RoomInventoryCalendar]:
    return list_calendar_range(db, room_type_id, start_date, end_date, actor=actor)
