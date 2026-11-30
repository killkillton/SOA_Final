from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import HotelSearchResult
from app.security import AuthUser, get_optional_user
from app.services import search_available_rooms

router = APIRouter(prefix="/api/v1/search", tags=["search"])


@router.get("/rooms", response_model=list[HotelSearchResult])
def search_rooms(
    city: str = Query(min_length=1),
    check_in_date: date = Query(...),
    check_out_date: date = Query(...),
    rooms_count: int = Query(default=1, ge=1),
    num_adults: int = Query(default=1, ge=1),
    num_children: int = Query(default=0, ge=0),
    is_accessible: bool | None = None,
    has_workspace: bool | None = None,
    user: AuthUser | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> list[HotelSearchResult]:
    return search_available_rooms(
        db=db,
        city=city,
        check_in=check_in_date,
        check_out=check_out_date,
        rooms_count=rooms_count,
        num_adults=num_adults,
        num_children=num_children,
        is_accessible=is_accessible,
        has_workspace=has_workspace,
        user=user,
    )
