from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Stay
from app.schemas import StayCreateInternalRequest, StayResponse
from app.security import verify_internal_api_key
from app.services import create_stay_for_booking

router = APIRouter(
    prefix="/api/v1/internal/stays",
    tags=["internal"],
    dependencies=[Depends(verify_internal_api_key)],
)


@router.post("", response_model=StayResponse, status_code=status.HTTP_201_CREATED)
def create_internal_stay(
    payload: StayCreateInternalRequest,
    db: Session = Depends(get_db),
) -> Stay:
    return create_stay_for_booking(
        db=db,
        booking_id=payload.booking_id,
        booking_item_id=payload.booking_item_id,
        hotel_id=payload.hotel_id,
    )
