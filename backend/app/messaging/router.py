from datetime import datetime, timezone
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import TenantContext, get_tenant_context, require_permission
from app.core.config import get_settings
from app.core.security import enforce_rate_limit, jwt_verifier
from app.database.models import (
    Conversation,
    ConversationMember,
    Message,
    MessageAttachment,
    MessageReceipt,
    Notification,
    OrganizationMember,
    Reaction,
    UserBlock,
    UserProfile,
)
from app.database.session import apply_rls_context, get_session_factory
from app.messaging.hub import realtime_hub
from app.messaging.schemas import (
    ConversationCreate,
    ConversationOut,
    MessageCreate,
    MessageForwardIn,
    MessageOut,
    MessageUpdate,
)

router = APIRouter(prefix="/messaging", tags=["messaging"])


async def _ensure_conversation_member(db: AsyncSession, ctx: TenantContext, conv_id: UUID) -> Conversation:
    conv = (
        await db.execute(
            select(Conversation).where(
                Conversation.id == conv_id,
                Conversation.organization_id == ctx.organization.id,
            )
        )
    ).scalar_one_or_none()
    if conv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
    cm = (
        await db.execute(
            select(ConversationMember).where(
                ConversationMember.conversation_id == conv_id,
                ConversationMember.user_id == ctx.user.user_id,
            )
        )
    ).scalar_one_or_none()
    if cm is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not a member of this conversation.")
    return conv


@router.post("/conversations", response_model=ConversationOut, status_code=status.HTTP_201_CREATED)
async def create_conversation(
    payload: ConversationCreate,
    ctx: TenantContext = Depends(require_permission("messaging.use")),
):
    target_ids = set(payload.member_user_ids)
    target_ids.add(ctx.user.user_id)

    # Verify all members belong to the same organization
    valid_members = set(
        (
            await ctx.db.execute(
                select(OrganizationMember.user_id).where(
                    OrganizationMember.organization_id == ctx.organization.id,
                    OrganizationMember.user_id.in_(target_ids),
                    OrganizationMember.status == "active",
                )
            )
        ).scalars().all()
    )
    if valid_members != target_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cross-organization conversations are prohibited.",
        )

    # Check user blocks for direct conversations
    if payload.conversation_type == "direct" and len(target_ids) == 2:
        other_id = next(uid for uid in target_ids if uid != ctx.user.user_id)
        blocked = (
            await ctx.db.execute(
                select(UserBlock).where(
                    UserBlock.organization_id == ctx.organization.id,
                    or_(
                        and_(UserBlock.blocker_id == ctx.user.user_id, UserBlock.blocked_id == other_id),
                        and_(UserBlock.blocker_id == other_id, UserBlock.blocked_id == ctx.user.user_id),
                    ),
                )
            )
        ).scalar_one_or_none()
        if blocked is not None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot start conversation due to user block.")

    conv = Conversation(
        organization_id=ctx.organization.id,
        conversation_type=payload.conversation_type,
        title=payload.title,
        community_id=payload.community_id,
        created_by=ctx.user.user_id,
    )
    ctx.db.add(conv)
    await ctx.db.flush()

    for uid in target_ids:
        ctx.db.add(
            ConversationMember(
                organization_id=ctx.organization.id,
                conversation_id=conv.id,
                user_id=uid,
                role="owner" if uid == ctx.user.user_id else "member",
            )
        )
    await ctx.db.flush()
    return ConversationOut.model_validate(conv)


@router.get("/conversations", response_model=List[ConversationOut])
async def list_conversations(ctx: TenantContext = Depends(get_tenant_context)):
    rows = (
        await ctx.db.execute(
            select(Conversation, ConversationMember.unread_count)
            .join(ConversationMember, ConversationMember.conversation_id == Conversation.id)
            .where(
                Conversation.organization_id == ctx.organization.id,
                ConversationMember.user_id == ctx.user.user_id,
            )
            .order_by(Conversation.last_message_at.desc().nullslast(), Conversation.created_at.desc())
        )
    ).all()
    out: List[ConversationOut] = []
    for conv, unread in rows:
        item = ConversationOut.model_validate(conv)
        item.unread_count = unread
        out.append(item)
    return out


@router.get("/conversations/{conversation_id}/messages", response_model=List[MessageOut])
async def list_messages(
    conversation_id: UUID,
    q: Optional[str] = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: TenantContext = Depends(get_tenant_context),
):
    await _ensure_conversation_member(ctx.db, ctx, conversation_id)
    stmt = (
        select(Message, UserProfile)
        .join(UserProfile, UserProfile.id == Message.sender_id)
        .where(
            Message.conversation_id == conversation_id,
            Message.organization_id == ctx.organization.id,
            Message.deleted_at.is_(None),
        )
    )
    if q:
        stmt = stmt.where(Message.content.ilike(f"%{q.strip()}%"))
    rows = (await ctx.db.execute(stmt.order_by(Message.created_at.desc()).offset(offset).limit(limit))).all()
    return [
        MessageOut(
            id=m.id,
            organization_id=m.organization_id,
            conversation_id=m.conversation_id,
            sender_id=m.sender_id,
            sender_name=u.full_name,
            sender_avatar=u.avatar_url,
            reply_to_message_id=m.reply_to_message_id,
            forwarded_from_message_id=m.forwarded_from_message_id,
            content=m.content,
            message_type=m.message_type,
            is_edited=m.is_edited,
            created_at=m.created_at,
            updated_at=m.updated_at,
        )
        for m, u in reversed(rows)
    ]


@router.post("/conversations/{conversation_id}/messages", response_model=MessageOut, status_code=status.HTTP_201_CREATED)
async def send_message(
    conversation_id: UUID,
    payload: MessageCreate,
    ctx: TenantContext = Depends(require_permission("messaging.use")),
):
    settings = get_settings()
    await enforce_rate_limit(f"ws_msg:{ctx.user.user_id}", limit=settings.rate_limit_ws_messages)
    conv = await _ensure_conversation_member(ctx.db, ctx, conversation_id)

    if not payload.content.strip() and not payload.attachments:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Message cannot be empty.")

    msg = Message(
        organization_id=ctx.organization.id,
        conversation_id=conv.id,
        sender_id=ctx.user.user_id,
        reply_to_message_id=payload.reply_to_message_id,
        content=payload.content,
        message_type=payload.message_type,
    )
    ctx.db.add(msg)
    await ctx.db.flush()

    for att in payload.attachments:
        ctx.db.add(
            MessageAttachment(
                organization_id=ctx.organization.id,
                message_id=msg.id,
                resource_id=att.resource_id,
                file_name=att.file_name,
                mime_type=att.mime_type,
                file_size_bytes=att.file_size_bytes,
                storage_path=att.storage_path,
            )
        )

    conv.last_message_at = datetime.now(timezone.utc)
    members = (
        await ctx.db.execute(
            select(ConversationMember).where(ConversationMember.conversation_id == conv.id)
        )
    ).scalars().all()
    target_user_ids = set()
    for m in members:
        target_user_ids.add(str(m.user_id))
        if m.user_id != ctx.user.user_id:
            m.unread_count += 1
            ctx.db.add(
                MessageReceipt(
                    organization_id=ctx.organization.id,
                    message_id=msg.id,
                    user_id=m.user_id,
                    status="sent",
                )
            )
            if not m.is_muted:
                ctx.db.add(
                    Notification(
                        organization_id=ctx.organization.id,
                        recipient_id=m.user_id,
                        actor_id=ctx.user.user_id,
                        notification_type="message",
                        title=f"New message from {ctx.user.profile.full_name}",
                        body=conv.title or "Direct message",
                        entity_type="conversation",
                        entity_id=conv.id,
                    )
                )

    await ctx.db.flush()
    out = MessageOut(
        id=msg.id,
        organization_id=msg.organization_id,
        conversation_id=msg.conversation_id,
        sender_id=msg.sender_id,
        sender_name=ctx.user.profile.full_name,
        sender_avatar=ctx.user.profile.avatar_url,
        reply_to_message_id=msg.reply_to_message_id,
        forwarded_from_message_id=msg.forwarded_from_message_id,
        content=msg.content,
        message_type=msg.message_type,
        is_edited=msg.is_edited,
        created_at=msg.created_at,
        updated_at=msg.updated_at,
    )
    await realtime_hub.broadcast_to_users(
        str(ctx.organization.id),
        target_user_ids,
        {"type": "message.created", "message": out.model_dump(mode="json")},
    )
    return out


@router.patch("/messages/{message_id}", response_model=MessageOut)
async def edit_message(
    message_id: UUID,
    payload: MessageUpdate,
    ctx: TenantContext = Depends(get_tenant_context),
):
    msg = (
        await ctx.db.execute(
            select(Message).where(
                Message.id == message_id,
                Message.organization_id == ctx.organization.id,
                Message.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if msg is None or msg.sender_id != ctx.user.user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot edit this message.")
    msg.content = payload.content
    msg.is_edited = True
    await ctx.db.flush()
    return MessageOut(
        id=msg.id,
        organization_id=msg.organization_id,
        conversation_id=msg.conversation_id,
        sender_id=msg.sender_id,
        sender_name=ctx.user.profile.full_name,
        sender_avatar=ctx.user.profile.avatar_url,
        reply_to_message_id=msg.reply_to_message_id,
        forwarded_from_message_id=msg.forwarded_from_message_id,
        content=msg.content,
        message_type=msg.message_type,
        is_edited=msg.is_edited,
        created_at=msg.created_at,
        updated_at=msg.updated_at,
    )


@router.delete("/messages/{message_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_message(message_id: UUID, ctx: TenantContext = Depends(get_tenant_context)):
    msg = (
        await ctx.db.execute(
            select(Message).where(
                Message.id == message_id,
                Message.organization_id == ctx.organization.id,
                Message.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if msg is None or msg.sender_id != ctx.user.user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot delete this message.")
    msg.deleted_at = datetime.now(timezone.utc)


@router.post("/messages/{message_id}/forward", response_model=MessageOut, status_code=status.HTTP_201_CREATED)
async def forward_message(
    message_id: UUID,
    payload: MessageForwardIn,
    ctx: TenantContext = Depends(require_permission("messaging.use")),
):
    src = (
        await ctx.db.execute(
            select(Message).where(
                Message.id == message_id,
                Message.organization_id == ctx.organization.id,
                Message.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if src is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source message not found in this organization.")
    await _ensure_conversation_member(ctx.db, ctx, src.conversation_id)
    target_conv = await _ensure_conversation_member(ctx.db, ctx, payload.target_conversation_id)

    fwd = Message(
        organization_id=ctx.organization.id,
        conversation_id=target_conv.id,
        sender_id=ctx.user.user_id,
        forwarded_from_message_id=src.id,
        content=src.content,
        message_type=src.message_type,
    )
    ctx.db.add(fwd)
    target_conv.last_message_at = datetime.now(timezone.utc)
    await ctx.db.flush()
    return MessageOut(
        id=fwd.id,
        organization_id=fwd.organization_id,
        conversation_id=fwd.conversation_id,
        sender_id=fwd.sender_id,
        sender_name=ctx.user.profile.full_name,
        sender_avatar=ctx.user.profile.avatar_url,
        reply_to_message_id=fwd.reply_to_message_id,
        forwarded_from_message_id=fwd.forwarded_from_message_id,
        content=fwd.content,
        message_type=fwd.message_type,
        is_edited=fwd.is_edited,
        created_at=fwd.created_at,
        updated_at=fwd.updated_at,
    )


@router.post("/conversations/{conversation_id}/read")
async def mark_conversation_read(conversation_id: UUID, ctx: TenantContext = Depends(get_tenant_context)):
    await _ensure_conversation_member(ctx.db, ctx, conversation_id)
    cm = (
        await ctx.db.execute(
            select(ConversationMember).where(
                ConversationMember.conversation_id == conversation_id,
                ConversationMember.user_id == ctx.user.user_id,
            )
        )
    ).scalar_one()
    cm.unread_count = 0
    cm.last_read_at = datetime.now(timezone.utc)
    await ctx.db.flush()
    return {"unread_count": 0}


@router.post("/users/{target_user_id}/block", status_code=status.HTTP_201_CREATED)
async def block_user(target_user_id: UUID, ctx: TenantContext = Depends(get_tenant_context)):
    if target_user_id == ctx.user.user_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot block yourself.")
    existing = (
        await ctx.db.execute(
            select(UserBlock).where(
                UserBlock.organization_id == ctx.organization.id,
                UserBlock.blocker_id == ctx.user.user_id,
                UserBlock.blocked_id == target_user_id,
            )
        )
    ).scalar_one_or_none()
    if existing is None:
        ctx.db.add(
            UserBlock(
                organization_id=ctx.organization.id,
                blocker_id=ctx.user.user_id,
                blocked_id=target_user_id,
            )
        )
        await ctx.db.flush()
    return {"blocked": True}


@router.get("/presence")
async def get_presence(ctx: TenantContext = Depends(get_tenant_context)):
    return realtime_hub.get_online_users(str(ctx.organization.id))


@router.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    token: str = Query(...),
    organization_id: UUID = Query(...),
):
    """Authenticated WebSocket channel verifying JWT and active organization membership."""
    try:
        claims = await jwt_verifier.verify_token(token)
        user_id = UUID(str(claims["sub"]))
    except Exception:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    factory = get_session_factory()
    async with factory() as session:
        await apply_rls_context(session, str(user_id), claims)
        mem = (
            await session.execute(
                select(OrganizationMember).where(
                    OrganizationMember.organization_id == organization_id,
                    OrganizationMember.user_id == user_id,
                    OrganizationMember.status == "active",
                )
            )
        ).scalar_one_or_none()
        if mem is None:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

    org_str = str(organization_id)
    user_str = str(user_id)
    await realtime_hub.connect(org_str, user_str, websocket)
    try:
        while True:
            data = await websocket.receive_json()
            event_type = data.get("type")
            if event_type == "typing":
                conv_id = data.get("conversation_id")
                if conv_id:
                    async with factory() as session:
                        await apply_rls_context(session, user_str, claims)
                        is_mem = (
                            await session.execute(
                                select(ConversationMember).where(
                                    ConversationMember.conversation_id == UUID(str(conv_id)),
                                    ConversationMember.organization_id == organization_id,
                                    ConversationMember.user_id == user_id,
                                )
                            )
                        ).scalar_one_or_none()
                        if is_mem is not None:
                            members = (
                                await session.execute(
                                    select(ConversationMember.user_id).where(
                                        ConversationMember.conversation_id == UUID(str(conv_id))
                                    )
                                )
                            ).scalars().all()
                            targets = {str(uid) for uid in members if str(uid) != user_str}
                            await realtime_hub.broadcast_to_users(
                                org_str,
                                targets,
                                {"type": "typing", "conversation_id": str(conv_id), "user_id": user_str},
                            )
    except WebSocketDisconnect:
        await realtime_hub.disconnect(org_str, user_str, websocket)
