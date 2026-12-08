from datetime import datetime
from typing import Literal, Optional
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field


class CommunityCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    slug: str = Field(min_length=2, max_length=100, pattern=r"^[a-z0-9-]+$")
    description: str = Field(default="", max_length=2000)
    department_id: Optional[UUID] = None
    visibility: Literal["public", "private"] = "public"
    join_policy: Literal["open", "approval_required", "invite_only"] = "open"
    logo_url: Optional[str] = None
    cover_url: Optional[str] = None


class CommunityUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=160)
    description: Optional[str] = Field(default=None, max_length=2000)
    visibility: Optional[Literal["public", "private"]] = None
    join_policy: Optional[Literal["open", "approval_required", "invite_only"]] = None
    logo_url: Optional[str] = None
    cover_url: Optional[str] = None
    is_archived: Optional[bool] = None


class CommunityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    department_id: Optional[UUID] = None
    name: str
    slug: str
    description: str
    logo_url: Optional[str] = None
    cover_url: Optional[str] = None
    visibility: str
    join_policy: str
    created_by: UUID
    member_count: int
    is_archived: bool
    my_membership_status: Optional[str] = None
    my_role: Optional[str] = None
    created_at: datetime


class CommunityMemberOut(BaseModel):
    id: UUID
    community_id: UUID
    user_id: UUID
    full_name: str
    avatar_url: Optional[str] = None
    designation: str = ""
    role: str
    status: str
    joined_at: datetime


class CommunityMemberUpdate(BaseModel):
    role: Optional[Literal["admin", "moderator", "member"]] = None
    status: Optional[Literal["active", "pending", "banned"]] = None


class CommunityInviteIn(BaseModel):
    invitee_id: UUID
