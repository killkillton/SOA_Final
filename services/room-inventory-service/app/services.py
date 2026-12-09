from pathlib import Path
import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.clients import bind_partner_hotel
from app.config import settings
from app.models import (
    CustomerSegment,
    Hotel,
    HotelService,
    HotelStatus,
    InventoryHold,
    InventoryHoldStatus,
    PhysicalRoom,
    PhysicalRoomStatus,
    RatePlan,
    RoomInventoryCalendar,
    RoomType,
)
from app.redis_client import (
    acquire_room_locks,
    get_cached_city_hotels,
    invalidate_city_hotels_cache,
    release_room_locks,
    set_cached_city_hotels,
)
from app.schemas import (
    CalendarUpsertRangeRequest,
    HotelCommissionUpdateRequest,
    HotelCreateRequest,
    HotelSearchResult,
    HotelServiceCreateRequest,
    HotelServiceUpdateRequest,
    HotelStatusUpdateRequest,
    HotelUpdateRequest,
    HoldCreateRequest,
    InternalHotelPhysicalRoomResponse,
    InternalQuoteRequest,
    InternalQuoteResponse,
    PhysicalRoomCreateRequest,
    PhysicalRoomStatusUpdateRequest,
    PriceBreakdown,
    RatePlanCreateRequest,
    RatePlanQuote,
    RatePlanUpdateRequest,
    RoomTypeCreateRequest,
    RoomTypeSearchResult,
    RoomTypeUpdateRequest,
)
from app.security import AuthUser

ALLOWED_ROOM_TRANSITIONS: dict[PhysicalRoomStatus, set[PhysicalRoomStatus]] = {
    PhysicalRoomStatus.AVAILABLE: {PhysicalRoomStatus.OCCUPIED, PhysicalRoomStatus.MAINTENANCE},
    PhysicalRoomStatus.OCCUPIED: {PhysicalRoomStatus.CLEANING, PhysicalRoomStatus.MAINTENANCE},
    PhysicalRoomStatus.CLEANING: {PhysicalRoomStatus.AVAILABLE, PhysicalRoomStatus.MAINTENANCE},
    PhysicalRoomStatus.MAINTENANCE: {PhysicalRoomStatus.AVAILABLE, PhysicalRoomStatus.CLEANING},
}

DEFAULT_LATE_CHECKOUT_POLICY: dict = {
    "tiers": [
        {"from": "12:00", "to": "15:00", "rate": 0.30},
        {"from": "15:00", "to": "18:00", "rate": 0.50},
        {"from": "18:00", "to": "24:00", "rate": 1.00},
    ]
}


def iter_nights(check_in: date, check_out: date) -> list[date]:
    if check_out <= check_in:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="check_out_date must be after check_in_date",
        )
    num_nights = (check_out - check_in).days
    return [check_in + timedelta(days=offset) for offset in range(num_nights)]


def round_vnd(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _nightly_rate(room_type: RoomType, rate_plan: RatePlan, cal_row: RoomInventoryCalendar) -> int:
    if cal_row.override_price is not None:
        return cal_row.override_price
    return max(0, room_type.base_price + rate_plan.price_modifier)


def compute_price_breakdown(
    room_type: RoomType,
    rate_plan: RatePlan,
    calendar_rows: list[RoomInventoryCalendar],
    rooms_count: int,
    num_adults: int,
    num_children: int,
    vat_rate: Decimal | None = None,
) -> PriceBreakdown:
    nights = len(calendar_rows)
    nightly_sum = sum(_nightly_rate(room_type, rate_plan, row) for row in calendar_rows)
    extra_adults = max(0, num_adults - room_type.max_adults * rooms_count)
    extra_guest_total = (
        extra_adults * rate_plan.extra_adult_fee + num_children * rate_plan.extra_child_fee
    ) * nights
    room_subtotal = nightly_sum * rooms_count + extra_guest_total

    effective_vat_rate = vat_rate if vat_rate is not None else settings.vat_rate
    service_charge = round_vnd(Decimal(room_subtotal) * settings.service_charge_rate)
    vat_amount = round_vnd(Decimal(room_subtotal + service_charge) * effective_vat_rate)
    total_amount = room_subtotal + service_charge + vat_amount
    return PriceBreakdown(
        nights=nights,
        room_subtotal=room_subtotal,
        service_charge=service_charge,
        vat_amount=vat_amount,
        total_amount=total_amount,
    )


def ensure_hotel_owner_or_admin(hotel: Hotel, actor: AuthUser) -> None:
    if actor.role == "ADMIN":
        return
    if actor.role == "HOTEL_PARTNER" and hotel.partner_user_id == actor.user_id:
        return
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this hotel")


def ensure_hotel_staff_or_owner_or_admin(hotel: Hotel, actor: AuthUser) -> None:
    if actor.role == "ADMIN":
        return
    if actor.role == "HOTEL_PARTNER" and hotel.partner_user_id == actor.user_id:
        return
    if actor.role == "HOTEL_STAFF" and actor.hotel_id == hotel.hotel_id:
        return
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this hotel")


def _get_hotel_or_404(db: Session, hotel_id: uuid.UUID) -> Hotel:
    hotel = db.scalar(select(Hotel).where(Hotel.hotel_id == hotel_id))
    if hotel is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hotel not found")
    return hotel


def _get_room_type_and_hotel(db: Session, room_type_id: uuid.UUID) -> tuple[RoomType, Hotel]:
    room_type = db.scalar(select(RoomType).where(RoomType.room_type_id == room_type_id))
    if room_type is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Room type not found")
    hotel = _get_hotel_or_404(db, room_type.hotel_id)
    return room_type, hotel


def create_hotel(db: Session, actor: AuthUser, payload: HotelCreateRequest) -> Hotel:
    partner_user_id = (
        payload.partner_user_id if (actor.role == "ADMIN" and payload.partner_user_id is not None) else actor.user_id
    )
    hotel = Hotel(
        partner_user_id=partner_user_id,
        name=payload.name,
        tax_code=payload.tax_code,
        city=payload.city.strip(),
        address=payload.address,
        star_rating=payload.star_rating,
        check_in_time=payload.check_in_time,
        check_out_time=payload.check_out_time,
        vat_rate=payload.vat_rate,
        status=HotelStatus.PENDING,
        image_urls=list(payload.image_urls or []),
    )
    db.add(hotel)
    db.commit()
    db.refresh(hotel)
    invalidate_city_hotels_cache(hotel.city)
    bind_partner_hotel(partner_user_id, hotel.hotel_id)
    return hotel


def list_hotels_by_partner_internal(db: Session, partner_user_id: uuid.UUID) -> list[Hotel]:
    return list(
        db.scalars(
            select(Hotel).where(Hotel.partner_user_id == partner_user_id).order_by(Hotel.name)
        )
    )


def list_public_hotels(db: Session, city: str | None) -> list[Hotel]:
    stmt = select(Hotel).where(Hotel.status == HotelStatus.ACTIVE)
    if city is not None and city.strip():
        stmt = stmt.where(func.lower(Hotel.city) == city.strip().lower())
    return list(db.scalars(stmt.order_by(Hotel.name)))


def list_my_hotels(db: Session, actor: AuthUser) -> list[Hotel]:
    stmt = select(Hotel)
    if actor.role != "ADMIN":
        stmt = stmt.where(Hotel.partner_user_id == actor.user_id)
    return list(db.scalars(stmt.order_by(Hotel.name)))


def get_hotel_detail(db: Session, hotel_id: uuid.UUID, actor: AuthUser | None) -> Hotel:
    hotel = _get_hotel_or_404(db, hotel_id)
    if hotel.status != HotelStatus.ACTIVE:
        if actor is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Hotel is not active")
        ensure_hotel_staff_or_owner_or_admin(hotel, actor)
    return hotel


def update_hotel(db: Session, hotel_id: uuid.UUID, actor: AuthUser, payload: HotelUpdateRequest) -> Hotel:
    hotel = _get_hotel_or_404(db, hotel_id)
    ensure_hotel_owner_or_admin(hotel, actor)
    old_city = hotel.city
    updates = payload.model_dump(exclude_unset=True)
    if "city" in updates and updates["city"] is not None:
        updates["city"] = updates["city"].strip()
    for field, value in updates.items():
        setattr(hotel, field, value)
    db.commit()
    db.refresh(hotel)
    invalidate_city_hotels_cache(old_city)
    if hotel.city.lower() != old_city.lower():
        invalidate_city_hotels_cache(hotel.city)
    return hotel


def admin_update_hotel_status(db: Session, hotel_id: uuid.UUID, payload: HotelStatusUpdateRequest) -> Hotel:
    hotel = _get_hotel_or_404(db, hotel_id)
    hotel.status = payload.status
    db.commit()
    db.refresh(hotel)
    invalidate_city_hotels_cache(hotel.city)
    return hotel


def admin_update_hotel_commission(
    db: Session,
    hotel_id: uuid.UUID,
    payload: HotelCommissionUpdateRequest,
) -> Hotel:
    hotel = _get_hotel_or_404(db, hotel_id)
    hotel.commission_rate = payload.commission_rate
    db.commit()
    db.refresh(hotel)
    invalidate_city_hotels_cache(hotel.city)
    return hotel


def create_room_type(
    db: Session,
    hotel_id: uuid.UUID,
    actor: AuthUser,
    payload: RoomTypeCreateRequest,
) -> RoomType:
    hotel = _get_hotel_or_404(db, hotel_id)
    ensure_hotel_owner_or_admin(hotel, actor)
    room_type = RoomType(hotel_id=hotel.hotel_id, **payload.model_dump())
    db.add(room_type)
    db.commit()
    db.refresh(room_type)
    return room_type


def list_room_types(db: Session, hotel_id: uuid.UUID, actor: AuthUser | None) -> list[RoomType]:
    hotel = get_hotel_detail(db, hotel_id, actor)
    return list(db.scalars(select(RoomType).where(RoomType.hotel_id == hotel.hotel_id).order_by(RoomType.name)))


def update_room_type(
    db: Session,
    room_type_id: uuid.UUID,
    actor: AuthUser,
    payload: RoomTypeUpdateRequest,
) -> RoomType:
    room_type, hotel = _get_room_type_and_hotel(db, room_type_id)
    ensure_hotel_owner_or_admin(hotel, actor)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(room_type, field, value)
    db.commit()
    db.refresh(room_type)
    return room_type


def create_physical_room(
    db: Session,
    room_type_id: uuid.UUID,
    actor: AuthUser,
    payload: PhysicalRoomCreateRequest,
) -> PhysicalRoom:
    room_type, hotel = _get_room_type_and_hotel(db, room_type_id)
    ensure_hotel_owner_or_admin(hotel, actor)
    physical_room = PhysicalRoom(
        room_type_id=room_type.room_type_id,
        room_number=payload.room_number,
        floor=payload.floor,
        is_near_elevator=payload.is_near_elevator,
        status=PhysicalRoomStatus.AVAILABLE,
    )
    db.add(physical_room)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Room number already exists for this room type",
        ) from exc
    db.refresh(physical_room)
    return physical_room


def list_physical_rooms(
    db: Session,
    room_type_id: uuid.UUID,
    actor: AuthUser,
    room_status: PhysicalRoomStatus | None,
    is_near_elevator: bool | None,
) -> list[PhysicalRoom]:
    room_type, hotel = _get_room_type_and_hotel(db, room_type_id)
    ensure_hotel_staff_or_owner_or_admin(hotel, actor)
    stmt = select(PhysicalRoom).where(PhysicalRoom.room_type_id == room_type.room_type_id)
    if room_status is not None:
        stmt = stmt.where(PhysicalRoom.status == room_status)
    if is_near_elevator is not None:
        stmt = stmt.where(PhysicalRoom.is_near_elevator == is_near_elevator)
    return list(db.scalars(stmt.order_by(PhysicalRoom.floor, PhysicalRoom.room_number)))


def _transition_physical_room_status(
    db: Session,
    room: PhysicalRoom,
    new_status: PhysicalRoomStatus,
) -> PhysicalRoom:
    if room.status != new_status and new_status not in ALLOWED_ROOM_TRANSITIONS[room.status]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Invalid physical room transition from {room.status.value} to {new_status.value}",
        )
    room.status = new_status
    db.commit()
    db.refresh(room)
    return room


def update_physical_room_status(
    db: Session,
    physical_room_id: uuid.UUID,
    actor: AuthUser,
    payload: PhysicalRoomStatusUpdateRequest,
) -> PhysicalRoom:
    room = db.scalar(select(PhysicalRoom).where(PhysicalRoom.physical_room_id == physical_room_id))
    if room is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Physical room not found")
    _, hotel = _get_room_type_and_hotel(db, room.room_type_id)
    ensure_hotel_staff_or_owner_or_admin(hotel, actor)
    return _transition_physical_room_status(db, room, payload.status)


def internal_update_physical_room_status(
    db: Session,
    physical_room_id: uuid.UUID,
    payload: PhysicalRoomStatusUpdateRequest,
) -> PhysicalRoom:
    room = db.scalar(select(PhysicalRoom).where(PhysicalRoom.physical_room_id == physical_room_id))
    if room is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Physical room not found")
    if payload.expected_hotel_id is not None:
        _, hotel = _get_room_type_and_hotel(db, room.room_type_id)
        if hotel.hotel_id != payload.expected_hotel_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Physical room does not belong to this hotel",
            )
    return _transition_physical_room_status(db, room, payload.status)


def create_rate_plan(
    db: Session,
    room_type_id: uuid.UUID,
    actor: AuthUser,
    payload: RatePlanCreateRequest,
) -> RatePlan:
    room_type, hotel = _get_room_type_and_hotel(db, room_type_id)
    ensure_hotel_owner_or_admin(hotel, actor)
    rate_plan = RatePlan(room_type_id=room_type.room_type_id, **payload.model_dump())
    db.add(rate_plan)
    db.commit()
    db.refresh(rate_plan)
    return rate_plan


def list_rate_plans(db: Session, room_type_id: uuid.UUID, actor: AuthUser | None) -> list[RatePlan]:
    room_type, hotel = _get_room_type_and_hotel(db, room_type_id)
    if hotel.status != HotelStatus.ACTIVE:
        if actor is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Hotel is not active")
        ensure_hotel_staff_or_owner_or_admin(hotel, actor)
    return list(
        db.scalars(select(RatePlan).where(RatePlan.room_type_id == room_type.room_type_id).order_by(RatePlan.name))
    )


def update_rate_plan(
    db: Session,
    rate_plan_id: uuid.UUID,
    actor: AuthUser,
    payload: RatePlanUpdateRequest,
) -> RatePlan:
    rate_plan = db.scalar(select(RatePlan).where(RatePlan.rate_plan_id == rate_plan_id))
    if rate_plan is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rate plan not found")
    _, hotel = _get_room_type_and_hotel(db, rate_plan.room_type_id)
    ensure_hotel_owner_or_admin(hotel, actor)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(rate_plan, field, value)
    db.commit()
    db.refresh(rate_plan)
    return rate_plan


def upsert_calendar_range(
    db: Session,
    room_type_id: uuid.UUID,
    actor: AuthUser,
    payload: CalendarUpsertRangeRequest,
) -> list[RoomInventoryCalendar]:
    if payload.start_date > payload.end_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="start_date must not be after end_date",
        )
    total_days = (payload.end_date - payload.start_date).days + 1
    if total_days > 365:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Calendar range cannot exceed 365 days",
        )

    room_type, hotel = _get_room_type_and_hotel(db, room_type_id)
    ensure_hotel_owner_or_admin(hotel, actor)

    existing_rows = list(
        db.scalars(
            select(RoomInventoryCalendar).where(
                RoomInventoryCalendar.room_type_id == room_type.room_type_id,
                RoomInventoryCalendar.date >= payload.start_date,
                RoomInventoryCalendar.date <= payload.end_date,
            )
        )
    )
    by_date = {row.date: row for row in existing_rows}

    result_rows: list[RoomInventoryCalendar] = []
    for offset in range(total_days):
        day = payload.start_date + timedelta(days=offset)
        existing = by_date.get(day)
        if existing is not None:
            if payload.allotment < existing.reserved_count:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Allotment cannot be less than reserved_count on {day.isoformat()}",
                )
            existing.allotment = payload.allotment
            existing.override_price = payload.override_price
            existing.is_stop_sell = payload.is_stop_sell
            existing.version += 1
            result_rows.append(existing)
        else:
            row = RoomInventoryCalendar(
                room_type_id=room_type.room_type_id,
                date=day,
                allotment=payload.allotment,
                reserved_count=0,
                override_price=payload.override_price,
                is_stop_sell=payload.is_stop_sell,
                version=1,
            )
            db.add(row)
            result_rows.append(row)

    db.commit()
    for row in result_rows:
        db.refresh(row)
    return sorted(result_rows, key=lambda r: r.date)


def list_calendar_range(
    db: Session,
    room_type_id: uuid.UUID,
    start_date: date,
    end_date: date,
    actor: AuthUser | None = None,
) -> list[RoomInventoryCalendar]:
    if start_date > end_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="start_date must not be after end_date",
        )
    _, hotel = _get_room_type_and_hotel(db, room_type_id)
    if hotel.status != HotelStatus.ACTIVE:
        if actor is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Hotel is not active")
        ensure_hotel_staff_or_owner_or_admin(hotel, actor)
    return list(
        db.scalars(
            select(RoomInventoryCalendar)
            .where(
                RoomInventoryCalendar.room_type_id == room_type_id,
                RoomInventoryCalendar.date >= start_date,
                RoomInventoryCalendar.date <= end_date,
            )
            .order_by(RoomInventoryCalendar.date.asc())
        )
    )


def _is_rate_plan_eligible(target_segment: CustomerSegment | None, user: AuthUser | None) -> bool:
    if target_segment is None:
        return True
    if user is None:
        return False
    if target_segment == CustomerSegment.STUDENT:
        return user.customer_segment == "STUDENT" and user.student_verified
    return user.customer_segment == target_segment.value


def _get_active_hotels_in_city(db: Session, city: str) -> list[dict]:
    cached = get_cached_city_hotels(city)
    if cached is not None:
        return cached

    hotels = list_public_hotels(db, city)
    serialized = [
        {
            "hotel_id": str(h.hotel_id),
            "name": h.name,
            "city": h.city,
            "address": h.address,
            "star_rating": h.star_rating,
            "check_in_time": h.check_in_time.isoformat(),
            "check_out_time": h.check_out_time.isoformat(),
            "vat_rate": str(h.vat_rate) if h.vat_rate is not None else None,
            "image_urls": list(h.image_urls or []),
        }
        for h in hotels
    ]
    set_cached_city_hotels(city, serialized)
    return serialized


def search_available_rooms(
    db: Session,
    city: str,
    check_in: date,
    check_out: date,
    rooms_count: int,
    num_adults: int,
    num_children: int,
    is_accessible: bool | None,
    has_workspace: bool | None,
    user: AuthUser | None,
) -> list[HotelSearchResult]:
    if check_in < date.today():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="check_in_date cannot be in the past",
        )
    nights = iter_nights(check_in, check_out)
    hotel_dicts = _get_active_hotels_in_city(db, city)
    if not hotel_dicts:
        return []

    hotel_ids = [uuid.UUID(h["hotel_id"]) for h in hotel_dicts]
    rt_stmt = select(RoomType).where(RoomType.hotel_id.in_(hotel_ids))
    if is_accessible is True:
        rt_stmt = rt_stmt.where(RoomType.is_accessible.is_(True))
    if has_workspace is True:
        rt_stmt = rt_stmt.where(RoomType.has_workspace.is_(True))
    room_types = list(db.scalars(rt_stmt.order_by(RoomType.base_price.asc())))
    if not room_types:
        return []

    rt_ids = [rt.room_type_id for rt in room_types]
    cal_rows = list(
        db.scalars(
            select(RoomInventoryCalendar)
            .where(RoomInventoryCalendar.room_type_id.in_(rt_ids), RoomInventoryCalendar.date.in_(nights))
            .order_by(RoomInventoryCalendar.date.asc())
        )
    )
    cal_by_rt: dict[uuid.UUID, list[RoomInventoryCalendar]] = {}
    for row in cal_rows:
        cal_by_rt.setdefault(row.room_type_id, []).append(row)

    rate_plans = list(db.scalars(select(RatePlan).where(RatePlan.room_type_id.in_(rt_ids))))
    rp_by_rt: dict[uuid.UUID, list[RatePlan]] = {}
    for rp in rate_plans:
        rp_by_rt.setdefault(rp.room_type_id, []).append(rp)

    hotel_vat_by_id: dict[uuid.UUID, Decimal | None] = {
        uuid.UUID(h["hotel_id"]): (Decimal(h["vat_rate"]) if h.get("vat_rate") is not None else None)
        for h in hotel_dicts
    }
    results_by_hotel: dict[uuid.UUID, list[RoomTypeSearchResult]] = {}
    for rt in room_types:
        rt_cal = cal_by_rt.get(rt.room_type_id, [])
        if len(rt_cal) != len(nights) or any(row.is_stop_sell for row in rt_cal):
            continue
        min_avail = min(row.allotment - row.reserved_count for row in rt_cal)
        if min_avail < rooms_count:
            continue

        eligible_quotes: list[RatePlanQuote] = []
        for rp in rp_by_rt.get(rt.room_type_id, []):
            if not _is_rate_plan_eligible(rp.target_segment, user):
                continue
            price = compute_price_breakdown(
                rt,
                rp,
                rt_cal,
                rooms_count,
                num_adults,
                num_children,
                vat_rate=hotel_vat_by_id.get(rt.hotel_id),
            )
            eligible_quotes.append(
                RatePlanQuote(
                    rate_plan_id=rp.rate_plan_id,
                    name=rp.name,
                    target_segment=rp.target_segment,
                    is_refundable=rp.is_refundable,
                    free_cancel_hours=rp.free_cancel_hours,
                    extra_adult_fee=rp.extra_adult_fee,
                    extra_child_fee=rp.extra_child_fee,
                    late_checkout_policy_json=rp.late_checkout_policy_json,
                    price=price,
                )
            )
        if not eligible_quotes:
            continue

        results_by_hotel.setdefault(rt.hotel_id, []).append(
            RoomTypeSearchResult(
                room_type_id=rt.room_type_id,
                name=rt.name,
                max_adults=rt.max_adults,
                max_children=rt.max_children,
                available_rooms=min_avail,
                is_accessible=rt.is_accessible,
                has_workspace=rt.has_workspace,
                amenities_json=rt.amenities_json,
                rate_plans=eligible_quotes,
            )
        )

    search_results: list[HotelSearchResult] = []
    for h in hotel_dicts:
        hid = uuid.UUID(h["hotel_id"])
        rt_results = results_by_hotel.get(hid)
        if not rt_results:
            continue
        search_results.append(
            HotelSearchResult(
                hotel_id=hid,
                name=h["name"],
                city=h["city"],
                address=h["address"],
                star_rating=h["star_rating"],
                check_in_time=time.fromisoformat(h["check_in_time"]),
                check_out_time=time.fromisoformat(h["check_out_time"]),
                image_urls=list(h.get("image_urls") or []),
                room_types=rt_results,
            )
        )
    return search_results


def calculate_internal_quote(db: Session, payload: InternalQuoteRequest) -> InternalQuoteResponse:
    hotel = _get_hotel_or_404(db, payload.hotel_id)
    if hotel.status != HotelStatus.ACTIVE:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Hotel is not active")

    room_type = db.scalar(
        select(RoomType).where(RoomType.room_type_id == payload.room_type_id, RoomType.hotel_id == hotel.hotel_id)
    )
    if room_type is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Room type not found for hotel")

    rate_plan = db.scalar(
        select(RatePlan).where(
            RatePlan.rate_plan_id == payload.rate_plan_id,
            RatePlan.room_type_id == room_type.room_type_id,
        )
    )
    if rate_plan is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rate plan not found for room type")

    nights = iter_nights(payload.check_in_date, payload.check_out_date)
    cal_rows = list(
        db.scalars(
            select(RoomInventoryCalendar)
            .where(RoomInventoryCalendar.room_type_id == room_type.room_type_id, RoomInventoryCalendar.date.in_(nights))
            .order_by(RoomInventoryCalendar.date.asc())
        )
    )
    if len(cal_rows) != len(nights) or any(row.is_stop_sell for row in cal_rows):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Room type is unavailable for requested dates")
    if min(row.allotment - row.reserved_count for row in cal_rows) < payload.rooms_count:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Insufficient room allotment")

    price = compute_price_breakdown(
        room_type,
        rate_plan,
        cal_rows,
        payload.rooms_count,
        payload.num_adults,
        payload.num_children,
        vat_rate=hotel.vat_rate,
    )
    nightly_prices = [
        {"date": row.date.isoformat(), "price": _nightly_rate(room_type, rate_plan, row)} for row in cal_rows
    ]
    unit_price_snapshot = round_vnd(Decimal(sum(p["price"] for p in nightly_prices)) / Decimal(len(nightly_prices)))
    effective_vat_rate = hotel.vat_rate if hotel.vat_rate is not None else settings.vat_rate
    policy_snapshot_json = {
        "rate_plan_name": rate_plan.name,
        "target_segment": rate_plan.target_segment.value if rate_plan.target_segment else None,
        "is_refundable": rate_plan.is_refundable,
        "free_cancel_hours": rate_plan.free_cancel_hours,
        "cancellation_penalty_rate": str(rate_plan.cancellation_penalty_rate),
        "extra_adult_fee": rate_plan.extra_adult_fee,
        "extra_child_fee": rate_plan.extra_child_fee,
        "check_in_time": hotel.check_in_time.strftime("%H:%M") if hotel.check_in_time else "14:00",
        "check_out_time": hotel.check_out_time.strftime("%H:%M") if hotel.check_out_time else "12:00",
        "late_checkout_policy_json": rate_plan.late_checkout_policy_json or DEFAULT_LATE_CHECKOUT_POLICY,
        "vat_rate": str(effective_vat_rate),
        "nightly_prices": nightly_prices,
    }
    return InternalQuoteResponse(
        hotel_id=hotel.hotel_id,
        room_type_id=room_type.room_type_id,
        rate_plan_id=rate_plan.rate_plan_id,
        commission_rate=hotel.commission_rate,
        unit_price_snapshot=unit_price_snapshot,
        policy_snapshot_json=policy_snapshot_json,
        price=price,
    )


def create_inventory_hold(db: Session, payload: HoldCreateRequest) -> InventoryHold:
    nights = iter_nights(payload.check_in_date, payload.check_out_date)
    _, hotel = _get_room_type_and_hotel(db, payload.room_type_id)
    if hotel.status != HotelStatus.ACTIVE:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Hotel is not active")

    lock_token = str(uuid.uuid4())
    lock_keys = acquire_room_locks(payload.room_type_id, nights, lock_token)
    try:
        rows = list(
            db.scalars(
                select(RoomInventoryCalendar)
                .where(
                    RoomInventoryCalendar.room_type_id == payload.room_type_id,
                    RoomInventoryCalendar.date.in_(nights),
                )
                .order_by(RoomInventoryCalendar.date.asc())
            )
        )
        if len(rows) != len(nights):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Inventory calendar not configured for all requested nights",
            )

        for row in rows:
            if row.is_stop_sell or (row.allotment - row.reserved_count) < payload.rooms_count:
                db.rollback()
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Insufficient room allotment")

            res = db.execute(
                update(RoomInventoryCalendar)
                .where(
                    RoomInventoryCalendar.calendar_id == row.calendar_id,
                    RoomInventoryCalendar.version == row.version,
                    RoomInventoryCalendar.is_stop_sell.is_(False),
                    (RoomInventoryCalendar.reserved_count + payload.rooms_count) <= RoomInventoryCalendar.allotment,
                )
                .values(
                    reserved_count=RoomInventoryCalendar.reserved_count + payload.rooms_count,
                    version=RoomInventoryCalendar.version + 1,
                )
            )
            if res.rowcount != 1:
                db.rollback()
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Concurrent inventory conflict")

        hold = InventoryHold(
            booking_id=payload.booking_id,
            room_type_id=payload.room_type_id,
            check_in_date=payload.check_in_date,
            check_out_date=payload.check_out_date,
            rooms_count=payload.rooms_count,
            status=InventoryHoldStatus.HELD,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=settings.hold_ttl_minutes),
        )
        db.add(hold)
        db.commit()
        db.refresh(hold)
        return hold
    finally:
        release_room_locks(lock_keys, lock_token)


def confirm_inventory_hold(db: Session, hold_id: uuid.UUID) -> InventoryHold:
    hold = db.scalar(select(InventoryHold).where(InventoryHold.hold_id == hold_id))
    if hold is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Inventory hold not found")
    if hold.status == InventoryHoldStatus.CONFIRMED:
        return hold
    if hold.status != InventoryHoldStatus.HELD:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot confirm hold in status {hold.status.value}",
        )
    hold.status = InventoryHoldStatus.CONFIRMED
    db.commit()
    db.refresh(hold)
    return hold


def _release_hold_inventory(
    db: Session,
    hold: InventoryHold,
    target_status: InventoryHoldStatus,
    from_date: date | None = None,
) -> InventoryHold:
    start_date = max(hold.check_in_date, from_date) if from_date is not None else hold.check_in_date
    if start_date >= hold.check_out_date:
        hold.status = target_status
        db.commit()
        db.refresh(hold)
        return hold

    nights = iter_nights(start_date, hold.check_out_date)
    lock_token = str(uuid.uuid4())
    lock_keys = acquire_room_locks(hold.room_type_id, nights, lock_token)
    try:
        rows = list(
            db.scalars(
                select(RoomInventoryCalendar)
                .where(
                    RoomInventoryCalendar.room_type_id == hold.room_type_id,
                    RoomInventoryCalendar.date.in_(nights),
                )
                .order_by(RoomInventoryCalendar.date.asc())
            )
        )
        for row in rows:
            res = db.execute(
                update(RoomInventoryCalendar)
                .where(
                    RoomInventoryCalendar.calendar_id == row.calendar_id,
                    RoomInventoryCalendar.version == row.version,
                    RoomInventoryCalendar.reserved_count >= hold.rooms_count,
                )
                .values(
                    reserved_count=RoomInventoryCalendar.reserved_count - hold.rooms_count,
                    version=RoomInventoryCalendar.version + 1,
                )
            )
            if res.rowcount != 1:
                db.rollback()
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Concurrent inventory conflict")

        hold.status = target_status
        db.commit()
        db.refresh(hold)
        return hold
    finally:
        release_room_locks(lock_keys, lock_token)


def release_inventory_hold(
    db: Session,
    hold_id: uuid.UUID,
    from_date: date | None = None,
) -> InventoryHold:
    hold = db.scalar(select(InventoryHold).where(InventoryHold.hold_id == hold_id))
    if hold is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Inventory hold not found")
    if hold.status in (InventoryHoldStatus.RELEASED, InventoryHoldStatus.EXPIRED):
        return hold
    return _release_hold_inventory(db, hold, InventoryHoldStatus.RELEASED, from_date=from_date)


def expire_inventory_hold(db: Session, hold_id: uuid.UUID) -> InventoryHold:
    hold = db.scalar(select(InventoryHold).where(InventoryHold.hold_id == hold_id))
    if hold is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Inventory hold not found")
    if hold.status != InventoryHoldStatus.HELD:
        return hold
    return _release_hold_inventory(db, hold, InventoryHoldStatus.EXPIRED)


def list_hotel_physical_rooms_internal(
    db: Session,
    hotel_id: uuid.UUID,
) -> list[InternalHotelPhysicalRoomResponse]:
    _get_hotel_or_404(db, hotel_id)
    rows = db.execute(
        select(PhysicalRoom, RoomType)
        .join(RoomType, PhysicalRoom.room_type_id == RoomType.room_type_id)
        .where(RoomType.hotel_id == hotel_id)
        .order_by(PhysicalRoom.floor.asc().nulls_last(), PhysicalRoom.room_number.asc())
    ).all()
    return [
        InternalHotelPhysicalRoomResponse(
            physical_room_id=pr.physical_room_id,
            room_type_id=rt.room_type_id,
            room_type_name=rt.name,
            base_price=rt.base_price,
            room_number=pr.room_number,
            floor=pr.floor,
            is_near_elevator=pr.is_near_elevator,
            status=pr.status,
        )
        for pr, rt in rows
    ]


def _resolve_partner_hotel(db: Session, actor: AuthUser, requested_hotel_id: uuid.UUID | None) -> Hotel:
    if requested_hotel_id is not None:
        hotel = _get_hotel_or_404(db, requested_hotel_id)
        ensure_hotel_owner_or_admin(hotel, actor)
        return hotel
    if actor.hotel_id is not None:
        hotel = _get_hotel_or_404(db, actor.hotel_id)
        ensure_hotel_owner_or_admin(hotel, actor)
        return hotel
    if actor.role == "HOTEL_PARTNER":
        hotel = db.scalar(
            select(Hotel)
            .where(Hotel.partner_user_id == actor.user_id)
            .order_by(Hotel.created_at.asc())
        )
        if hotel is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No hotel found for this partner")
        return hotel
    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="hotel_id is required for admin")


def _resolve_staff_hotel_id(db: Session, actor: AuthUser, requested_hotel_id: uuid.UUID | None) -> uuid.UUID:
    if actor.role == "HOTEL_STAFF":
        if actor.hotel_id is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Staff account is not bound to a hotel")
        return actor.hotel_id
    if actor.role == "HOTEL_PARTNER":
        return _resolve_partner_hotel(db, actor, requested_hotel_id).hotel_id
    if actor.role == "ADMIN":
        target = requested_hotel_id or actor.hotel_id
        if target is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="hotel_id is required for admin")
        _get_hotel_or_404(db, target)
        return target
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")


def list_partner_services(
    db: Session,
    actor: AuthUser,
    hotel_id: uuid.UUID | None = None,
    include_inactive: bool = True,
) -> list[HotelService]:
    hotel = _resolve_partner_hotel(db, actor, hotel_id)
    stmt = select(HotelService).where(HotelService.hotel_id == hotel.hotel_id)
    if not include_inactive:
        stmt = stmt.where(HotelService.is_active.is_(True))
    return list(
        db.scalars(
            stmt.order_by(HotelService.category.asc(), HotelService.name.asc(), HotelService.created_at.asc())
        )
    )


def create_partner_service(
    db: Session,
    actor: AuthUser,
    payload: HotelServiceCreateRequest,
) -> HotelService:
    hotel = _resolve_partner_hotel(db, actor, payload.hotel_id)
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Service name cannot be empty")
    desc = payload.description.strip() if payload.description else None
    svc = HotelService(
        hotel_id=hotel.hotel_id,
        category=payload.category,
        name=name,
        description=desc or None,
        unit_price=int(payload.unit_price),
        is_active=payload.is_active,
    )
    db.add(svc)
    db.commit()
    db.refresh(svc)
    return svc


def update_partner_service(
    db: Session,
    service_id: uuid.UUID,
    actor: AuthUser,
    payload: HotelServiceUpdateRequest,
) -> HotelService:
    svc = db.scalar(select(HotelService).where(HotelService.service_id == service_id))
    if svc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hotel service not found")
    hotel = _get_hotel_or_404(db, svc.hotel_id)
    ensure_hotel_owner_or_admin(hotel, actor)

    updates = payload.model_dump(exclude_unset=True)
    if "name" in updates:
        trimmed = (updates["name"] or "").strip()
        if not trimmed:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Service name cannot be empty")
        updates["name"] = trimmed
    if "description" in updates:
        updates["description"] = updates["description"].strip() if updates["description"] else None
    if "unit_price" in updates and updates["unit_price"] is not None:
        updates["unit_price"] = int(updates["unit_price"])

    for key, value in updates.items():
        setattr(svc, key, value)

    db.commit()
    db.refresh(svc)
    return svc


def list_staff_services(
    db: Session,
    actor: AuthUser,
    hotel_id: uuid.UUID | None = None,
    active_only: bool = True,
) -> list[HotelService]:
    scoped_hotel_id = _resolve_staff_hotel_id(db, actor, hotel_id)
    stmt = select(HotelService).where(HotelService.hotel_id == scoped_hotel_id)
    if active_only:
        stmt = stmt.where(HotelService.is_active.is_(True))
    return list(
        db.scalars(
            stmt.order_by(HotelService.category.asc(), HotelService.name.asc(), HotelService.created_at.asc())
        )
    )


def get_hotel_service_internal(
    db: Session,
    hotel_id: uuid.UUID,
    service_id: uuid.UUID,
) -> HotelService:
    svc = db.scalar(
        select(HotelService).where(
            HotelService.service_id == service_id,
            HotelService.hotel_id == hotel_id,
        )
    )
    if svc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Hotel service not found for this hotel",
        )
    return svc


ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_IMAGE_CONTENT_TYPES = {"image/jpeg", "image/jpg", "image/png", "image/webp"}
MAX_HOTEL_IMAGES = 12


def _hotel_media_dir(hotel_id: uuid.UUID) -> Path:
    return Path(settings.media_root).resolve() / "hotels" / str(hotel_id)


def _validate_safe_filename(filename: str) -> str:
    clean = Path(filename).name
    if not clean or clean != filename or ".." in filename or "/" in filename or "\\" in filename:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid image filename")
    return clean


def upload_hotel_image(
    db: Session,
    hotel_id: uuid.UUID,
    actor: AuthUser,
    file: UploadFile,
) -> Hotel:
    hotel = _get_hotel_or_404(db, hotel_id)
    ensure_hotel_owner_or_admin(hotel, actor)

    current_urls = list(hotel.image_urls or [])
    if len(current_urls) >= MAX_HOTEL_IMAGES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Maximum {MAX_HOTEL_IMAGES} images allowed per hotel",
        )

    orig_name = file.filename or ""
    ext = Path(orig_name).suffix.lower()
    ctype = (file.content_type or "").lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        if ctype in ("image/jpeg", "image/jpg"):
            ext = ".jpg"
        elif ctype == "image/png":
            ext = ".png"
        elif ctype == "image/webp":
            ext = ".webp"
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unsupported image format. Allowed: jpg, jpeg, png, webp",
            )
    if ctype and not ctype.startswith("image/") and ctype != "application/octet-stream":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="File must be an image")

    raw = file.file.read(settings.max_image_size_bytes + 1)
    if not raw:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded image file is empty")
    if len(raw) > settings.max_image_size_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Image exceeds maximum size of {settings.max_image_size_bytes // (1024 * 1024)} MB",
        )

    target_dir = _hotel_media_dir(hotel.hotel_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex}{ext}"
    (target_dir / stored_name).write_bytes(raw)

    public_url = f"/api/v1/hotels/{hotel.hotel_id}/images/{stored_name}"
    hotel.image_urls = current_urls + [public_url]
    db.commit()
    db.refresh(hotel)
    invalidate_city_hotels_cache(hotel.city)
    return hotel


def get_hotel_image_path(hotel_id: uuid.UUID, filename: str) -> Path:
    safe_name = _validate_safe_filename(filename)
    path = _hotel_media_dir(hotel_id) / safe_name
    if not path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Image not found")
    return path


def delete_hotel_image(
    db: Session,
    hotel_id: uuid.UUID,
    actor: AuthUser,
    filename: str,
) -> Hotel:
    hotel = _get_hotel_or_404(db, hotel_id)
    ensure_hotel_owner_or_admin(hotel, actor)
    safe_name = _validate_safe_filename(filename)

    target_url = f"/api/v1/hotels/{hotel.hotel_id}/images/{safe_name}"
    current_urls = list(hotel.image_urls or [])
    new_urls = [u for u in current_urls if u != target_url]

    file_path = _hotel_media_dir(hotel.hotel_id) / safe_name
    if len(new_urls) == len(current_urls) and not file_path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Image not found on hotel")

    if file_path.is_file():
        file_path.unlink(missing_ok=True)

    hotel.image_urls = new_urls
    db.commit()
    db.refresh(hotel)
    invalidate_city_hotels_cache(hotel.city)
    return hotel
