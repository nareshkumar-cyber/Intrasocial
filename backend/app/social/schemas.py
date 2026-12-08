from datetime import datetime
from typing import Dict, List, Literal, Optional
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field


PostType = Literal["text", "image", "video", "document", "project_update", "announcement", "poll", "event"]
PostVisibility = Literal["organization", "department", "community", "private", "followers"]
ReactionType = Literal["like", "love", "celebrate", "insightful", "support", "laugh"]


class PostMediaIn(BaseModel):
    media_type: Literal["image", "video", "document"]
    storage_path: str
    file_name: str
    mime_type: str
    file_size_bytes: int = Field(ge=0)


class PostMediaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    media_type: str
    storage_path: str
    file_name: str
    mime_type: str
    file_size_bytes: int
    sort_order: int


class PostCreate(BaseModel):
    post_type: PostType = "text"
    title: str = Field(default="", max_length=300)
    content: str = Field(min_length=1, max_length=20000)
    visibility: PostVisibility = "organization"
    department_id: Optional[UUID] = None
    community_id: Optional[UUID] = None
    is_announcement: bool = False
    media: List[PostMediaIn] = []


class PostUpdate(BaseModel):
    title: Optional[str] = Field(default=None, max_length=300)
    content: Optional[str] = Field(default=None, min_length=1, max_length=20000)
    visibility: Optional[PostVisibility] = None


class AuthorSummary(BaseModel):
    id: UUID
    full_name: str
    username: Optional[str] = None
    avatar_url: Optional[str] = None
    designation: str = ""


class PostOut(BaseModel):
    id: UUID
    organization_id: UUID
    author: AuthorSummary
    department_id: Optional[UUID] = None
    community_id: Optional[UUID] = None
    post_type: str
    title: str
    content: str
    visibility: str
    is_pinned: bool
    is_edited: bool
    moderation_status: str
    likes_count: int
    comments_count: int
    shares_count: int
    reaction_breakdown: Dict[str, int] = {}
    my_reaction: Optional[str] = None
    is_bookmarked: bool = False
    hashtags: List[str] = []
    media: List[PostMediaOut] = []
    created_at: datetime
    updated_at: datetime


class CommentCreate(BaseModel):
    content: str = Field(min_length=1, max_length=5000)
    parent_comment_id: Optional[UUID] = None


class CommentUpdate(BaseModel):
    content: str = Field(min_length=1, max_length=5000)


class CommentOut(BaseModel):
    id: UUID
    post_id: UUID
    author: AuthorSummary
    parent_comment_id: Optional[UUID] = None
    content: str
    is_edited: bool
    moderation_status: str
    created_at: datetime
    updated_at: datetime


class ReactionToggle(BaseModel):
    reaction_type: ReactionType = "like"


class PostShareIn(BaseModel):
    shared_note: str = Field(default="", max_length=1000)


class PostReportIn(BaseModel):
    target_type: Literal["post", "comment"] = "post"
    reason: str = Field(min_length=3, max_length=160)
    details: str = Field(default="", max_length=2000)


class HashtagOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tag: str
    usage_count: int
