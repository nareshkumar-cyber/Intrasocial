from datetime import datetime
from typing import List, Optional
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field


class UserProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    full_name: str
    username: Optional[str] = None
    avatar_url: Optional[str] = None
    bio: str = ""
    designation: str = ""
    academic_or_employee_id: str = ""
    department_label: str = ""
    phone: str = ""
    lan_role: str = "approved_member"
    account_status: str
    is_platform_super_admin: bool
    last_login_at: Optional[datetime] = None
    created_at: datetime


class UserProfileUpdate(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    username: Optional[str] = Field(default=None, min_length=3, max_length=60, pattern=r"^[a-zA-Z0-9_.-]+$")
    avatar_url: Optional[str] = Field(default=None, max_length=1000)
    bio: Optional[str] = Field(default=None, max_length=2000)
    designation: Optional[str] = Field(default=None, max_length=160)
    academic_or_employee_id: Optional[str] = Field(default=None, max_length=120)
    department_label: Optional[str] = Field(default=None, max_length=160)
    phone: Optional[str] = Field(default=None, max_length=40)


class MembershipSummaryOut(BaseModel):
    organization_id: UUID
    organization_name: str
    organization_slug: str
    brand_color: str
    logo_url: Optional[str] = None
    role_slug: str
    role_name: str
    department_id: Optional[UUID] = None
    status: str
    permissions: List[str] = []


class MeResponse(BaseModel):
    profile: UserProfileOut
    memberships: List[MembershipSummaryOut]


class UserSessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: Optional[UUID] = None
    device_label: str
    ip_address: Optional[str] = None
    user_agent: str
    is_active: bool
    last_active_at: datetime
    revoked_at: Optional[datetime] = None
    created_at: datetime


class RegisterSessionIn(BaseModel):
    device_label: str = Field(default="Web Browser", max_length=200)
    organization_id: Optional[UUID] = None


class LocalRegisterIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    email: str = Field(min_length=4, max_length=320)
    password: str = Field(min_length=8, max_length=128)
    username: Optional[str] = Field(default=None, min_length=3, max_length=60, pattern=r"^[a-zA-Z0-9_.-]+$")


class LocalLoginIn(BaseModel):
    email: str = Field(min_length=4, max_length=320)
    password: str = Field(min_length=1, max_length=128)
    device_label: str = Field(default="LAN Browser", max_length=200)


class FixerPasswordResetIn(BaseModel):
    """Payload for the reserved recovery administrator to reset a member password."""

    email: str = Field(min_length=4, max_length=320)
    new_password: Optional[str] = Field(default=None, min_length=8, max_length=128)
    unlock: bool = True


class QuickJoinIn(BaseModel):
    """Username-only community join used by the QR/link invite flow."""

    username: str = Field(min_length=3, max_length=32, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*$")
    invite_token: Optional[str] = Field(default=None, max_length=200)
    device_label: str = Field(default="QR Join", max_length=200)


class LocalAuthOut(BaseModel):
    access_token: Optional[str] = None
    token_type: str = "bearer"
    status: str
    message: str
    profile: UserProfileOut
