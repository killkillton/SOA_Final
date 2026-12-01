import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.schemas import (
    BindPartnerHotelRequest,
    StudentVerificationConfirmOtpRequest,
    StudentVerificationCreateRequest,
    StudentVerificationResponse,
    UserProfileUpdate,
    UserResponse,
)
from app.security import get_current_user, verify_internal_api_key
from app.services import (
    admin_get_user,
    bind_partner_hotel_internal,
    confirm_student_verification_otp,
    list_my_student_verifications,
    request_student_verification,
    update_my_profile,
)

router = APIRouter(tags=["users"])


@router.get("/api/v1/users/me", response_model=UserResponse)
def read_me(current_user: User = Depends(get_current_user)) -> User:
    return current_user


@router.patch("/api/v1/users/me", response_model=UserResponse)
def update_me(
    payload: UserProfileUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    return update_my_profile(db, current_user, payload)


@router.post(
    "/api/v1/users/me/student-verification/request",
    response_model=StudentVerificationResponse,
    status_code=status.HTTP_201_CREATED,
)
def request_student_verification_endpoint(
    payload: StudentVerificationCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StudentVerificationResponse:
    return request_student_verification(db, current_user, payload)


@router.post(
    "/api/v1/users/me/student-verification/confirm-otp",
    response_model=StudentVerificationResponse,
)
def confirm_student_verification_endpoint(
    payload: StudentVerificationConfirmOtpRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StudentVerificationResponse:
    return confirm_student_verification_otp(db, current_user, payload)


@router.get(
    "/api/v1/users/me/student-verification",
    response_model=list[StudentVerificationResponse],
)
def list_my_student_verifications_endpoint(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[StudentVerificationResponse]:
    return list_my_student_verifications(db, current_user)


@router.get(
    "/api/v1/internal/users/{user_id}",
    response_model=UserResponse,
    dependencies=[Depends(verify_internal_api_key)],
)
def read_internal_user(user_id: uuid.UUID, db: Session = Depends(get_db)) -> User:
    return admin_get_user(db, user_id)


@router.patch(
    "/api/v1/internal/users/{user_id}/hotel",
    response_model=UserResponse,
    dependencies=[Depends(verify_internal_api_key)],
)
def bind_internal_user_hotel(
    user_id: uuid.UUID,
    payload: BindPartnerHotelRequest,
    db: Session = Depends(get_db),
) -> User:
    return bind_partner_hotel_internal(db, user_id, payload.hotel_id)
