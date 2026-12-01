import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.models import CustomerSegment, StudentVerificationStatus, UserRole


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: uuid.UUID
    firebase_uid: str | None
    email: str
    full_name: str
    phone: str | None
    role: UserRole
    customer_segment: CustomerSegment | None
    date_of_birth: date | None
    student_verified: bool
    hotel_id: uuid.UUID | None
    is_active: bool
    created_at: datetime
    updated_at: datetime | None


class VerifyTokenResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: uuid.UUID
    firebase_uid: str | None
    email: str
    role: UserRole
    customer_segment: CustomerSegment | None
    student_verified: bool
    hotel_id: uuid.UUID | None
    is_active: bool


class AuthSyncRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=1)
    phone: str | None = None
    date_of_birth: date | None = None


class UserProfileUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=1)
    phone: str | None = None
    date_of_birth: date | None = None
    customer_segment: CustomerSegment | None = None


class StaffCreateRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1)
    phone: str | None = None
    hotel_id: uuid.UUID


class StaffUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=1)
    phone: str | None = None
    is_active: bool | None = None
    hotel_id: uuid.UUID | None = None


class AdminUserCreateRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1)
    phone: str | None = None
    role: UserRole = UserRole.CUSTOMER
    customer_segment: CustomerSegment | None = None
    date_of_birth: date | None = None
    student_verified: bool = False
    hotel_id: uuid.UUID | None = None
    is_active: bool = True


class AdminUserUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=1)
    phone: str | None = None
    role: UserRole | None = None
    customer_segment: CustomerSegment | None = None
    date_of_birth: date | None = None
    student_verified: bool | None = None
    hotel_id: uuid.UUID | None = None
    is_active: bool | None = None


class StudentVerificationCreateRequest(BaseModel):
    edu_email: EmailStr
    student_id_number: str | None = Field(default=None, max_length=64)
    school_name: str | None = Field(default=None, max_length=255)


class StudentVerificationConfirmOtpRequest(BaseModel):
    request_id: uuid.UUID
    otp_code: str = Field(min_length=4, max_length=12)


class StudentVerificationReviewRequest(BaseModel):
    status: Literal["APPROVED", "REJECTED"]
    reject_reason: str | None = None


class StudentVerificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    request_id: uuid.UUID
    user_id: uuid.UUID
    edu_email: str
    student_id_number: str | None
    school_name: str | None
    otp_verified: bool
    status: StudentVerificationStatus
    reviewed_by_admin_id: uuid.UUID | None
    reviewed_at: datetime | None
    reject_reason: str | None
    created_at: datetime
    updated_at: datetime | None
    dev_otp_code: str | None = None


class BindPartnerHotelRequest(BaseModel):
    hotel_id: uuid.UUID
