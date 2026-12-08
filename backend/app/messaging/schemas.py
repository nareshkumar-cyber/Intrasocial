from datetime import datetime
from typing import List, Literal, Optional
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field


class ConversationCreate(BaseModel):
    conversation_type: Literal["direct", "group", "community_channel"] = "direct"
    title: str = Field(default="", max_length=200)
    member_user_ids: List[UUID] = []
    community_id: Optional[UUID] = None


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    conversation_type: str
    title: str
    community_id: Optional[UUID] = None
    last_message_at: Optional[datetime] = None
    unread_count: int = 0
    created_at: datetime


class MessageAttachmentIn(BaseModel):
    resource_id: Optional[UUID] = None
    file_name: str
    mime_type: str
    file_size_bytes: int = Field(ge=0)
    storage_path: str


class MessageCreate(BaseModel):
    content: str = Field(default="", max_length=10000)
    message_type: Literal["text", "image", "document"] = "text"
    reply_to_message_id: Optional[UUID] = None
    attachments: List[MessageAttachmentIn] = []


class MessageUpdate(BaseModel):
    content: str = Field(min_length=1, max_length=10000)


class MessageForwardIn(BaseModel):
    target_conversation_id: UUID


class MessageOut(BaseModel):
    id: UUID
    organization_id: UUID
    conversation_id: UUID
    sender_id: UUID
    sender_name: str
    sender_avatar: Optional[str] = None
    reply_to_message_id: Optional[UUID] = None
    forwarded_from_message_id: Optional[UUID] = None
    content: str
    message_type: str
    is_edited: bool
    created_at: datetime
    updated_at: datetime
