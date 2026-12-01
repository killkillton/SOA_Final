import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import CustomerSegment, StudentVerificationStatus, User, UserRole
from app.schemas import (
    AdminUserCreateRequest,
    AdminUserUpdateRequest,
    StudentVerificationResponse,
    StudentVerificationReviewRequest,
    UserResponse,
)
from app.security import require_roles
from app.services import (
    admin_create_user,
    admin_get_user,
    admin_list_student_verifications,
    admin_list_users,
    admin_review_student_verification,
    admin_update_user,
)

router = APIRouter(
    prefix="/api/v1/admin/users",
    tags=["admin"],
    dependencies=[Depends(require_roles(UserRole.ADMIN))],
)

student_verifications_router = APIRouter(
    prefix="/api/v1/admin/student-verifications",
    tags=["admin"],
)


@router.get("", response_model=list[UserResponse])
def list_users(
    role: UserRole | None = None,
    customer_segment: CustomerSegment | None = None,
    is_active: bool | None = None,
    hotel_id: uuid.UUID | None = None,
    db: Session = Depends(get_db),
) -> list[User]:
    return admin_list_users(db, role, customer_segment, is_active, hotel_id)


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(payload: AdminUserCreateRequest, db: Session = Depends(get_db)) -> User:
    return admin_create_user(db, payload)


@router.get("/{user_id}", response_model=UserResponse)
def get_user(user_id: uuid.UUID, db: Session = Depends(get_db)) -> User:
    return admin_get_user(db, user_id)


@router.patch("/{user_id}", response_model=UserResponse)
def update_user(
    user_id: uuid.UUID,
    payload: AdminUserUpdateRequest,
    db: Session = Depends(get_db),
) -> User:
    return admin_update_user(db, user_id, payload)


@student_verifications_router.get("", response_model=list[StudentVerificationResponse])
def list_student_verifications(
    status_filter: StudentVerificationStatus | None = None,
    _admin: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> list[StudentVerificationResponse]:
    return admin_list_student_verifications(db, status_filter)


@student_verifications_router.patch("/{request_id}", response_model=StudentVerificationResponse)
def review_student_verification(
    request_id: uuid.UUID,
    payload: StudentVerificationReviewRequest,
    admin_actor: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> StudentVerificationResponse:
    return admin_review_student_verification(db, admin_actor, request_id, payload)
