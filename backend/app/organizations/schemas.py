from datetime import datetime
from typing import List, Literal, Optional
from uuid import UUID
from pydantic import BaseModel, ConfigDict, EmailStr, Field


class OrganizationCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    slug: str = Field(min_length=2, max_length=80, pattern=r"^[a-z0-9-]+$")
    org_type: Literal["university", "college", "company", "institute", "community", "private"] = "company"
    brand_color: str = Field(default="#2563eb", pattern=r"^#[0-9a-fA-F]{6}$")
    description: str = Field(default="", max_length=2000)
    logo_url: Optional[str] = None


class OrganizationUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    brand_color: Optional[str] = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    description: Optional[str] = Field(default=None, max_length=2000)
    logo_url: Optional[str] = None
    cover_url: Optional[str] = None


class OrganizationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    org_type: str
    logo_url: Optional[str] = None
    cover_url: Optional[str] = None
    brand_color: str
    description: str
    is_active: bool
    storage_limit_bytes: int
    storage_used_bytes: int
    subscription_tier: str
    created_at: datetime


class OrganizationSettingsUpdate(BaseModel):
    allow_domain_auto_join: Optional[bool] = None
    require_admin_approval: Optional[bool] = None
    allow_guest_access: Optional[bool] = None
    allowed_file_types: Optional[List[str]] = None
    max_upload_mb: Optional[int] = Field(default=None, ge=1, le=500)
    max_video_upload_mb: Optional[int] = Field(default=None, ge=1, le=2048)
    ai_rag_enabled: Optional[bool] = None
    ai_moderation_enabled: Optional[bool] = None
    ai_recommendations_enabled: Optional[bool] = None
    lan_only_mode: Optional[bool] = None
    retention_days: Optional[int] = Field(default=None, ge=30, le=3650)


class OrganizationSettingsOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    organization_id: UUID
    allow_domain_auto_join: bool
    require_admin_approval: bool
    allow_guest_access: bool
    allowed_file_types: List[str]
    max_upload_mb: int
    max_video_upload_mb: int
    ai_rag_enabled: bool
    ai_moderation_enabled: bool
    ai_recommendations_enabled: bool
    lan_only_mode: bool
    retention_days: int


class DepartmentCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    slug: str = Field(min_length=2, max_length=100, pattern=r"^[a-z0-9-]+$")
    description: str = Field(default="", max_length=1000)
    head_user_id: Optional[UUID] = None


class DepartmentUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=160)
    description: Optional[str] = Field(default=None, max_length=1000)
    head_user_id: Optional[UUID] = None


class DepartmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    name: str
    slug: str
    description: str
    head_user_id: Optional[UUID] = None
    created_at: datetime


class MemberOut(BaseModel):
    id: UUID
    organization_id: UUID
    user_id: UUID
    email: str
    full_name: str
    avatar_url: Optional[str] = None
    designation: str = ""
    role_id: UUID
    role_slug: str
    role_name: str
    department_id: Optional[UUID] = None
    status: str
    title: str
    joined_at: datetime


class MemberUpdate(BaseModel):
    role_id: Optional[UUID] = None
    department_id: Optional[UUID] = None
    status: Optional[Literal["active", "pending", "suspended", "removed"]] = None
    title: Optional[str] = Field(default=None, max_length=160)


class InvitationCreate(BaseModel):
    email: EmailStr
    role_slug: str = "member"
    department_id: Optional[UUID] = None
    expires_hours: int = Field(default=72, ge=1, le=720)


class InvitationCreatedOut(BaseModel):
    id: UUID
    email: str
    status: str
    expires_at: datetime
    invite_token: str  # Returned once to inviter for email/link delivery


class RoleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: Optional[UUID] = None
    name: str
    slug: str
    description: str
    is_system: bool
    priority: int
    permissions: List[str] = []


class CustomRoleCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    slug: str = Field(min_length=2, max_length=80, pattern=r"^[a-z0-9_-]+$")
    description: str = ""
    permission_keys: List[str] = []


class SupportGrantCreate(BaseModel):
    super_admin_user_id: UUID
    reason: str = Field(min_length=10, max_length=500)
    duration_hours: int = Field(default=4, ge=1, le=72)


class SupportGrantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    super_admin_user_id: UUID
    granted_by: UUID
    reason: str
    expires_at: datetime
    revoked_at: Optional[datetime] = None
    created_at: datetime
