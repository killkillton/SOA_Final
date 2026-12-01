import uuid
from datetime import date, datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.clients import get_hotel_internal, list_partner_hotels_internal, send_notification_internal
from app.config import settings
from app.firebase import TokenIdentity
from app.models import (
    CustomerSegment,
    StudentVerificationRequest,
    StudentVerificationStatus,
    User,
    UserRole,
)
from app.redis_client import generate_and_store_otp, verify_otp
from app.schemas import (
    AdminUserCreateRequest,
    AdminUserUpdateRequest,
    AuthSyncRequest,
    StaffCreateRequest,
    StaffUpdateRequest,
    StudentVerificationConfirmOtpRequest,
    StudentVerificationCreateRequest,
    StudentVerificationResponse,
    StudentVerificationReviewRequest,
    UserProfileUpdate,
)


def calculate_age(dob: date, today: date | None = None) -> int:
    ref = today or date.today()
    return ref.year - dob.year - ((ref.month, ref.day) < (dob.month, dob.day))


def is_edu_email(email: str) -> bool:
    domain = email.strip().lower().split("@")[-1]
    return domain.endswith(".edu") or ".edu." in domain


def _assert_partner_owns_hotel(actor: User, hotel_id: uuid.UUID) -> None:
    if actor.role == UserRole.ADMIN:
        return
    if actor.role != UserRole.HOTEL_PARTNER:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions")
    if actor.hotel_id is not None and actor.hotel_id == hotel_id:
        return

    hotel = get_hotel_internal(hotel_id)
    if hotel is not None and hotel.get("partner_user_id") == str(actor.user_id):
        return

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Cannot manage staff for a hotel you do not own",
    )


def sync_firebase_user(db: Session, identity: TokenIdentity, payload: AuthSyncRequest | None) -> User:
    email = identity.email.lower()
    user = db.scalar(select(User).where(User.firebase_uid == identity.firebase_uid))

    if user is None:
        user = db.scalar(select(User).where(User.email == email))
        if user is not None:
            # Admin/partner-provisioned accounts start with firebase_uid=None until their first Firebase login.
            if user.firebase_uid is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Email is already linked to another Firebase account",
                )
            user.firebase_uid = identity.firebase_uid

    if user is None:
        dob = payload.date_of_birth if payload else None
        full_name = (
            (payload.full_name.strip() if payload and payload.full_name else None)
            or identity.name
            or email.split("@")[0]
        )
        user = User(
            firebase_uid=identity.firebase_uid,
            email=email,
            full_name=full_name,
            phone=payload.phone if payload else None,
            date_of_birth=dob,
            role=UserRole.CUSTOMER,
            student_verified=False,
            customer_segment=CustomerSegment.SENIOR if (dob and calculate_age(dob) >= 60) else None,
            is_active=True,
        )
        db.add(user)
    elif not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is deactivated")

    db.commit()
    db.refresh(user)
    return user


def update_my_profile(db: Session, user: User, payload: UserProfileUpdate) -> User:
    updates = payload.model_dump(exclude_unset=True)
    effective_dob = updates.get("date_of_birth", user.date_of_birth)
    effective_segment = updates.get("customer_segment", user.customer_segment)

    if effective_segment == CustomerSegment.SENIOR:
        if effective_dob is None or calculate_age(effective_dob) < 60:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Senior segment requires age 60 or older",
            )

    for field, value in updates.items():
        setattr(user, field, value)

    if (
        "date_of_birth" in updates
        and "customer_segment" not in updates
        and effective_dob is not None
        and calculate_age(effective_dob) >= 60
        and user.customer_segment is None
    ):
        user.customer_segment = CustomerSegment.SENIOR

    db.commit()
    db.refresh(user)
    return user


def _build_student_verification_response(
    req: StudentVerificationRequest,
    dev_otp_code: str | None = None,
) -> StudentVerificationResponse:
    return StudentVerificationResponse(
        request_id=req.request_id,
        user_id=req.user_id,
        edu_email=req.edu_email,
        student_id_number=req.student_id_number,
        school_name=req.school_name,
        otp_verified=req.otp_verified,
        status=req.status,
        reviewed_by_admin_id=req.reviewed_by_admin_id,
        reviewed_at=req.reviewed_at,
        reject_reason=req.reject_reason,
        created_at=req.created_at,
        updated_at=req.updated_at,
        dev_otp_code=dev_otp_code,
    )


def request_student_verification(
    db: Session,
    actor: User,
    payload: StudentVerificationCreateRequest,
) -> StudentVerificationResponse:
    edu_email = payload.edu_email.strip().lower()
    if not is_edu_email(edu_email) and not payload.student_id_number:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Student verification requires a valid .edu email or student ID number",
        )

    req = StudentVerificationRequest(
        user_id=actor.user_id,
        edu_email=edu_email,
        student_id_number=payload.student_id_number.strip() if payload.student_id_number else None,
        school_name=payload.school_name.strip() if payload.school_name else None,
        otp_verified=False,
        status=StudentVerificationStatus.PENDING,
    )
    db.add(req)
    db.commit()
    db.refresh(req)

    dev_otp: str | None = None
    if is_edu_email(edu_email):
        otp_code = generate_and_store_otp("STUDENT_VERIFY", actor.user_id, req.request_id)
        send_notification_internal(
            user_id=actor.user_id,
            notif_type="OTP",
            recipient_email=edu_email,
            subject="Student Verification OTP",
            body=f"Your student verification OTP is: {otp_code} (valid for {settings.otp_ttl_seconds}s).",
        )
        if settings.auth_dev_mode:
            dev_otp = otp_code

    return _build_student_verification_response(req, dev_otp_code=dev_otp)


def confirm_student_verification_otp(
    db: Session,
    actor: User,
    payload: StudentVerificationConfirmOtpRequest,
) -> StudentVerificationResponse:
    req = db.scalar(
        select(StudentVerificationRequest).where(
            StudentVerificationRequest.request_id == payload.request_id,
            StudentVerificationRequest.user_id == actor.user_id,
        )
    )
    if req is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Verification request not found")
    if req.status == StudentVerificationStatus.REJECTED:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Verification request was rejected")
    if not is_edu_email(req.edu_email):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Non-.edu verification requests require admin review",
        )

    verify_otp("STUDENT_VERIFY", actor.user_id, req.request_id, payload.otp_code)
    req.otp_verified = True
    req.status = StudentVerificationStatus.APPROVED
    req.reviewed_at = datetime.now(timezone.utc)
    actor.student_verified = True
    actor.customer_segment = CustomerSegment.STUDENT

    db.commit()
    db.refresh(req)
    return _build_student_verification_response(req)


def list_my_student_verifications(db: Session, actor: User) -> list[StudentVerificationResponse]:
    rows = list(
        db.scalars(
            select(StudentVerificationRequest)
            .where(StudentVerificationRequest.user_id == actor.user_id)
            .order_by(StudentVerificationRequest.created_at.desc())
        )
    )
    return [_build_student_verification_response(r) for r in rows]


def admin_list_student_verifications(
    db: Session,
    status_filter: StudentVerificationStatus | None = None,
) -> list[StudentVerificationResponse]:
    stmt = select(StudentVerificationRequest)
    if status_filter is not None:
        stmt = stmt.where(StudentVerificationRequest.status == status_filter)
    rows = list(db.scalars(stmt.order_by(StudentVerificationRequest.created_at.desc())))
    return [_build_student_verification_response(r) for r in rows]


def admin_review_student_verification(
    db: Session,
    admin_actor: User,
    request_id: uuid.UUID,
    payload: StudentVerificationReviewRequest,
) -> StudentVerificationResponse:
    req = db.scalar(
        select(StudentVerificationRequest).where(StudentVerificationRequest.request_id == request_id)
    )
    if req is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Verification request not found")

    target_status = StudentVerificationStatus(payload.status)
    req.status = target_status
    req.reviewed_by_admin_id = admin_actor.user_id
    req.reviewed_at = datetime.now(timezone.utc)
    req.reject_reason = payload.reject_reason

    user = db.scalar(select(User).where(User.user_id == req.user_id))
    if user is not None:
        if target_status == StudentVerificationStatus.APPROVED:
            user.student_verified = True
            user.customer_segment = CustomerSegment.STUDENT
        elif target_status == StudentVerificationStatus.REJECTED:
            user.student_verified = False

    db.commit()
    db.refresh(req)
    return _build_student_verification_response(req)


def bind_partner_hotel_internal(db: Session, user_id: uuid.UUID, hotel_id: uuid.UUID) -> User:
    user = admin_get_user(db, user_id)
    if user.hotel_id is None:
        user.hotel_id = hotel_id
        db.commit()
        db.refresh(user)
    return user


def create_staff_account(db: Session, actor: User, payload: StaffCreateRequest) -> User:
    _assert_partner_owns_hotel(actor, payload.hotel_id)

    email = payload.email.lower()
    if db.scalar(select(User).where(User.email == email)) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already exists")

    staff = User(
        email=email,
        full_name=payload.full_name,
        phone=payload.phone,
        role=UserRole.HOTEL_STAFF,
        hotel_id=payload.hotel_id,
        firebase_uid=None,
        is_active=True,
    )
    db.add(staff)
    db.commit()
    db.refresh(staff)
    return staff


def list_staff_accounts(db: Session, actor: User, hotel_id: uuid.UUID | None) -> list[User]:
    stmt = select(User).where(User.role == UserRole.HOTEL_STAFF)
    if actor.role == UserRole.HOTEL_PARTNER:
        if hotel_id is not None:
            _assert_partner_owns_hotel(actor, hotel_id)
            stmt = stmt.where(User.hotel_id == hotel_id)
        else:
            owned_ids: set[uuid.UUID] = set()
            if actor.hotel_id is not None:
                owned_ids.add(actor.hotel_id)
            for h in list_partner_hotels_internal(actor.user_id):
                try:
                    owned_ids.add(uuid.UUID(str(h["hotel_id"])))
                except (KeyError, ValueError):
                    continue
            if not owned_ids:
                return []
            stmt = stmt.where(User.hotel_id.in_(owned_ids))
    elif hotel_id is not None:
        stmt = stmt.where(User.hotel_id == hotel_id)

    return list(db.scalars(stmt.order_by(User.email)))


def update_staff_account(
    db: Session,
    actor: User,
    staff_id: uuid.UUID,
    payload: StaffUpdateRequest,
) -> User:
    staff = db.scalar(select(User).where(User.user_id == staff_id, User.role == UserRole.HOTEL_STAFF))
    if staff is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Staff account not found")

    updates = payload.model_dump(exclude_unset=True)
    if actor.role == UserRole.HOTEL_PARTNER:
        if staff.hotel_id is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot manage unassigned staff")
        _assert_partner_owns_hotel(actor, staff.hotel_id)
        if "hotel_id" in updates and updates["hotel_id"] is not None:
            _assert_partner_owns_hotel(actor, updates["hotel_id"])

    for field, value in updates.items():
        setattr(staff, field, value)

    db.commit()
    db.refresh(staff)
    return staff


def admin_list_users(
    db: Session,
    role: UserRole | None,
    customer_segment: CustomerSegment | None,
    is_active: bool | None,
    hotel_id: uuid.UUID | None,
) -> list[User]:
    stmt = select(User)
    if role is not None:
        stmt = stmt.where(User.role == role)
    if customer_segment is not None:
        stmt = stmt.where(User.customer_segment == customer_segment)
    if is_active is not None:
        stmt = stmt.where(User.is_active == is_active)
    if hotel_id is not None:
        stmt = stmt.where(User.hotel_id == hotel_id)

    return list(db.scalars(stmt.order_by(User.email)))


def admin_create_user(db: Session, payload: AdminUserCreateRequest) -> User:
    if payload.role == UserRole.HOTEL_STAFF and payload.hotel_id is None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="HOTEL_STAFF requires hotel_id")

    email = payload.email.lower()
    if db.scalar(select(User).where(User.email == email)) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already exists")

    user = User(
        firebase_uid=None,
        email=email,
        full_name=payload.full_name,
        phone=payload.phone,
        role=payload.role,
        customer_segment=payload.customer_segment,
        date_of_birth=payload.date_of_birth,
        student_verified=payload.student_verified,
        hotel_id=payload.hotel_id,
        is_active=payload.is_active,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def admin_get_user(db: Session, user_id: uuid.UUID) -> User:
    user = db.scalar(select(User).where(User.user_id == user_id))
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return user


def admin_update_user(db: Session, user_id: uuid.UUID, payload: AdminUserUpdateRequest) -> User:
    user = admin_get_user(db, user_id)
    updates = payload.model_dump(exclude_unset=True)

    effective_role = updates.get("role", user.role)
    effective_hotel_id = updates.get("hotel_id", user.hotel_id)
    if effective_role == UserRole.HOTEL_STAFF and effective_hotel_id is None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="HOTEL_STAFF requires hotel_id")

    for field, value in updates.items():
        setattr(user, field, value)

    db.commit()
    db.refresh(user)
    return user
