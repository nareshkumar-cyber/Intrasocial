import re
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import TenantContext, get_tenant_context, require_permission
from app.database.models import (
    Bookmark,
    Comment,
    Community,
    CommunityMember,
    CommunityPost,
    Hashtag,
    Notification,
    Post,
    PostHashtag,
    PostMedia,
    PostReport,
    PostShare,
    Reaction,
    UserFollow,
    UserProfile,
)
from app.security.audit import record_audit_log
from app.social.schemas import (
    AuthorSummary,
    CommentCreate,
    CommentOut,
    CommentUpdate,
    HashtagOut,
    PostCreate,
    PostMediaOut,
    PostOut,
    PostReportIn,
    PostShareIn,
    PostUpdate,
    ReactionToggle,
)

router = APIRouter(prefix="/social", tags=["social"])

HASHTAG_RE = re.compile(r"#([a-zA-Z0-9_]{2,64})")
MENTION_RE = re.compile(r"@([a-zA-Z0-9_.-]{3,60})")


async def _can_user_view_post(db: AsyncSession, ctx: TenantContext, post: Post) -> bool:
    if post.organization_id != ctx.organization.id or post.deleted_at is not None:
        return False
    if post.author_id == ctx.user.user_id:
        return True
    if post.visibility == "organization":
        return True
    if post.visibility == "department":
        return bool(post.department_id and post.department_id == ctx.member.department_id)
    if post.visibility == "community":
        if not post.community_id:
            return False
        cm = (
            await db.execute(
                select(CommunityMember).where(
                    CommunityMember.community_id == post.community_id,
                    CommunityMember.user_id == ctx.user.user_id,
                    CommunityMember.status == "active",
                )
            )
        ).scalar_one_or_none()
        return cm is not None
    if post.visibility == "followers":
        flw = (
            await db.execute(
                select(UserFollow).where(
                    UserFollow.organization_id == ctx.organization.id,
                    UserFollow.follower_id == ctx.user.user_id,
                    UserFollow.following_id == post.author_id,
                )
            )
        ).scalar_one_or_none()
        return flw is not None
    return False


async def _serialize_post(db: AsyncSession, ctx: TenantContext, post: Post) -> PostOut:
    author = (await db.execute(select(UserProfile).where(UserProfile.id == post.author_id))).scalar_one()
    media_rows = (
        await db.execute(
            select(PostMedia).where(PostMedia.post_id == post.id).order_by(PostMedia.sort_order.asc())
        )
    ).scalars().all()
    react_rows = (
        await db.execute(
            select(Reaction.reaction_type, func.count(Reaction.id))
            .where(
                Reaction.organization_id == ctx.organization.id,
                Reaction.target_type == "post",
                Reaction.target_id == post.id,
            )
            .group_by(Reaction.reaction_type)
        )
    ).all()
    breakdown: Dict[str, int] = {rtype: int(cnt) for rtype, cnt in react_rows}
    my_react = (
        await db.execute(
            select(Reaction.reaction_type).where(
                Reaction.organization_id == ctx.organization.id,
                Reaction.target_type == "post",
                Reaction.target_id == post.id,
                Reaction.user_id == ctx.user.user_id,
            )
        )
    ).scalar_one_or_none()
    is_bookmarked = (
        await db.execute(
            select(Bookmark.id).where(
                Bookmark.organization_id == ctx.organization.id,
                Bookmark.user_id == ctx.user.user_id,
                Bookmark.post_id == post.id,
            )
        )
    ).scalar_one_or_none() is not None

    tag_rows = (
        await db.execute(
            select(Hashtag.tag)
            .join(PostHashtag, PostHashtag.hashtag_id == Hashtag.id)
            .where(PostHashtag.post_id == post.id)
        )
    ).scalars().all()

    return PostOut(
        id=post.id,
        organization_id=post.organization_id,
        author=AuthorSummary(
            id=author.id,
            full_name=author.full_name,
            username=author.username,
            avatar_url=author.avatar_url,
            designation=author.designation,
        ),
        department_id=post.department_id,
        community_id=post.community_id,
        post_type=post.post_type,
        title=post.title,
        content=post.content,
        visibility=post.visibility,
        is_pinned=post.is_pinned,
        is_edited=post.is_edited,
        moderation_status=post.moderation_status,
        likes_count=post.likes_count,
        comments_count=post.comments_count,
        shares_count=post.shares_count,
        reaction_breakdown=breakdown,
        my_reaction=my_react,
        is_bookmarked=is_bookmarked,
        hashtags=list(tag_rows),
        media=[PostMediaOut.model_validate(m) for m in media_rows],
        created_at=post.created_at,
        updated_at=post.updated_at,
    )


@router.post("/posts", response_model=PostOut, status_code=status.HTTP_201_CREATED)
async def create_post(
    payload: PostCreate,
    ctx: TenantContext = Depends(require_permission("social.post")),
):
    if payload.post_type == "announcement" and "content.announce" not in ctx.permissions:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Announcement permission required.")

    if payload.visibility == "department" and not payload.department_id:
        payload.department_id = ctx.member.department_id
        if not payload.department_id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Department ID required for department-only posts.")

    if payload.community_id:
        cm = (
            await ctx.db.execute(
                select(CommunityMember).where(
                    CommunityMember.community_id == payload.community_id,
                    CommunityMember.organization_id == ctx.organization.id,
                    CommunityMember.user_id == ctx.user.user_id,
                    CommunityMember.status == "active",
                )
            )
        ).scalar_one_or_none()
        if cm is None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You must be an active community member to post here.")

    post = Post(
        organization_id=ctx.organization.id,
        author_id=ctx.user.user_id,
        department_id=payload.department_id,
        community_id=payload.community_id,
        post_type=payload.post_type,
        title=payload.title,
        content=payload.content,
        visibility=payload.visibility,
    )
    ctx.db.add(post)
    await ctx.db.flush()

    if payload.community_id:
        ctx.db.add(
            CommunityPost(
                organization_id=ctx.organization.id,
                community_id=payload.community_id,
                post_id=post.id,
                is_announcement=payload.is_announcement,
            )
        )

    for idx, m in enumerate(payload.media):
        ctx.db.add(
            PostMedia(
                organization_id=ctx.organization.id,
                post_id=post.id,
                media_type=m.media_type,
                storage_path=m.storage_path,
                file_name=m.file_name,
                mime_type=m.mime_type,
                file_size_bytes=m.file_size_bytes,
                sort_order=idx,
            )
        )

    tags = {t.lower() for t in HASHTAG_RE.findall(payload.content)}
    for tag in tags:
        ht = (
            await ctx.db.execute(
                select(Hashtag).where(Hashtag.organization_id == ctx.organization.id, Hashtag.tag == tag)
            )
        ).scalar_one_or_none()
        if ht is None:
            ht = Hashtag(organization_id=ctx.organization.id, tag=tag, usage_count=1)
            ctx.db.add(ht)
            await ctx.db.flush()
        else:
            ht.usage_count += 1
        ctx.db.add(PostHashtag(organization_id=ctx.organization.id, post_id=post.id, hashtag_id=ht.id))

    mentions = {m.lower() for m in MENTION_RE.findall(payload.content)}
    if mentions:
        mentioned_users = (
            await ctx.db.execute(
                select(UserProfile).where(func.lower(UserProfile.username).in_(mentions))
            )
        ).scalars().all()
        for mu in mentioned_users:
            if mu.id != ctx.user.user_id:
                ctx.db.add(
                    Notification(
                        organization_id=ctx.organization.id,
                        recipient_id=mu.id,
                        actor_id=ctx.user.user_id,
                        notification_type="mention",
                        title=f"{ctx.user.profile.full_name} mentioned you",
                        body=payload.title or payload.content[:140],
                        entity_type="post",
                        entity_id=post.id,
                    )
                )

    await ctx.db.flush()
    return await _serialize_post(ctx.db, ctx, post)


@router.get("/feed", response_model=List[PostOut])
async def get_feed(
    feed_type: Literal["latest", "popular", "following", "department", "community", "bookmarks"] = "latest",
    department_id: Optional[UUID] = None,
    community_id: Optional[UUID] = None,
    hashtag: Optional[str] = None,
    limit: int = Query(default=20, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    ctx: TenantContext = Depends(get_tenant_context),
):
    stmt = select(Post).where(
        Post.organization_id == ctx.organization.id,
        Post.deleted_at.is_(None),
        Post.moderation_status != "removed",
    )

    if feed_type == "department":
        target_dept = department_id or ctx.member.department_id
        if not target_dept:
            return []
        stmt = stmt.where(Post.department_id == target_dept)
    elif feed_type == "community":
        if not community_id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="community_id is required for community feed.")
        stmt = stmt.where(Post.community_id == community_id)
    elif feed_type == "following":
        following_ids = select(UserFollow.following_id).where(
            UserFollow.organization_id == ctx.organization.id,
            UserFollow.follower_id == ctx.user.user_id,
        )
        stmt = stmt.where(or_(Post.author_id.in_(following_ids), Post.author_id == ctx.user.user_id))
    elif feed_type == "bookmarks":
        bookmarked_ids = select(Bookmark.post_id).where(
            Bookmark.organization_id == ctx.organization.id,
            Bookmark.user_id == ctx.user.user_id,
        )
        stmt = stmt.where(Post.id.in_(bookmarked_ids))

    if hashtag:
        clean_tag = hashtag.lstrip("#").lower()
        tagged_ids = (
            select(PostHashtag.post_id)
            .join(Hashtag, Hashtag.id == PostHashtag.hashtag_id)
            .where(Hashtag.organization_id == ctx.organization.id, Hashtag.tag == clean_tag)
        )
        stmt = stmt.where(Post.id.in_(tagged_ids))

    if feed_type == "popular":
        stmt = stmt.order_by(
            Post.is_pinned.desc(),
            (Post.likes_count + Post.comments_count * 2 + Post.shares_count * 3).desc(),
            Post.created_at.desc(),
        )
    else:
        stmt = stmt.order_by(Post.is_pinned.desc(), Post.created_at.desc())

    # Fetch over-provisioned batch and enforce per-post visibility ACL strictly on server
    candidates = (await ctx.db.execute(stmt.offset(offset).limit(limit * 2))).scalars().all()
    visible_posts: List[PostOut] = []
    for p in candidates:
        if await _can_user_view_post(ctx.db, ctx, p):
            visible_posts.append(await _serialize_post(ctx.db, ctx, p))
            if len(visible_posts) >= limit:
                break
    return visible_posts


@router.get("/posts/{post_id}", response_model=PostOut)
async def get_post(post_id: UUID, ctx: TenantContext = Depends(get_tenant_context)):
    post = (
        await ctx.db.execute(
            select(Post).where(Post.id == post_id, Post.organization_id == ctx.organization.id, Post.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if post is None or not await _can_user_view_post(ctx.db, ctx, post):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found.")
    return await _serialize_post(ctx.db, ctx, post)


@router.patch("/posts/{post_id}", response_model=PostOut)
async def update_post(
    post_id: UUID,
    payload: PostUpdate,
    ctx: TenantContext = Depends(get_tenant_context),
):
    post = (
        await ctx.db.execute(
            select(Post).where(Post.id == post_id, Post.organization_id == ctx.organization.id, Post.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if post is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found.")
    if post.author_id != ctx.user.user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the post owner can edit this post.")

    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(post, k, v)
    post.is_edited = True
    await ctx.db.flush()
    return await _serialize_post(ctx.db, ctx, post)


@router.delete("/posts/{post_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_post(post_id: UUID, ctx: TenantContext = Depends(get_tenant_context)):
    post = (
        await ctx.db.execute(
            select(Post).where(Post.id == post_id, Post.organization_id == ctx.organization.id, Post.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if post is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found.")
    if post.author_id != ctx.user.user_id and "content.moderate" not in ctx.permissions:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to delete this post.")
    post.deleted_at = datetime.now(timezone.utc)
    await record_audit_log(
        ctx.db,
        action="post.deleted",
        actor_user_id=ctx.user.user_id,
        organization_id=ctx.organization.id,
        target_type="post",
        target_id=post.id,
    )


@router.post("/posts/{post_id}/pin", response_model=PostOut)
async def toggle_pin_post(
    post_id: UUID,
    ctx: TenantContext = Depends(require_permission("content.pin")),
):
    post = (
        await ctx.db.execute(
            select(Post).where(Post.id == post_id, Post.organization_id == ctx.organization.id, Post.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if post is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found.")
    post.is_pinned = not post.is_pinned
    await ctx.db.flush()
    return await _serialize_post(ctx.db, ctx, post)


@router.post("/posts/{post_id}/reactions")
async def react_to_post(
    post_id: UUID,
    payload: ReactionToggle,
    ctx: TenantContext = Depends(get_tenant_context),
):
    post = (
        await ctx.db.execute(
            select(Post).where(Post.id == post_id, Post.organization_id == ctx.organization.id, Post.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if post is None or not await _can_user_view_post(ctx.db, ctx, post):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found.")

    existing = (
        await ctx.db.execute(
            select(Reaction).where(
                Reaction.organization_id == ctx.organization.id,
                Reaction.user_id == ctx.user.user_id,
                Reaction.target_type == "post",
                Reaction.target_id == post_id,
            )
        )
    ).scalar_one_or_none()

    if existing is None:
        ctx.db.add(
            Reaction(
                organization_id=ctx.organization.id,
                user_id=ctx.user.user_id,
                target_type="post",
                target_id=post_id,
                reaction_type=payload.reaction_type,
            )
        )
        post.likes_count += 1
        if post.author_id != ctx.user.user_id:
            ctx.db.add(
                Notification(
                    organization_id=ctx.organization.id,
                    recipient_id=post.author_id,
                    actor_id=ctx.user.user_id,
                    notification_type="like",
                    title=f"{ctx.user.profile.full_name} reacted to your post",
                    body=post.title or post.content[:120],
                    entity_type="post",
                    entity_id=post.id,
                )
            )
        state = payload.reaction_type
    elif existing.reaction_type == payload.reaction_type:
        await ctx.db.delete(existing)
        post.likes_count = max(0, post.likes_count - 1)
        state = None
    else:
        existing.reaction_type = payload.reaction_type
        state = payload.reaction_type

    await ctx.db.flush()
    return {"reaction": state, "likes_count": post.likes_count}


@router.post("/posts/{post_id}/bookmark")
async def add_bookmark(post_id: UUID, ctx: TenantContext = Depends(get_tenant_context)):
    post = (
        await ctx.db.execute(
            select(Post).where(Post.id == post_id, Post.organization_id == ctx.organization.id, Post.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if post is None or not await _can_user_view_post(ctx.db, ctx, post):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found.")
    existing = (
        await ctx.db.execute(
            select(Bookmark).where(
                Bookmark.organization_id == ctx.organization.id,
                Bookmark.user_id == ctx.user.user_id,
                Bookmark.post_id == post_id,
            )
        )
    ).scalar_one_or_none()
    if existing is None:
        ctx.db.add(Bookmark(organization_id=ctx.organization.id, user_id=ctx.user.user_id, post_id=post_id))
        await ctx.db.flush()
    return {"bookmarked": True}


@router.delete("/posts/{post_id}/bookmark")
async def remove_bookmark(post_id: UUID, ctx: TenantContext = Depends(get_tenant_context)):
    existing = (
        await ctx.db.execute(
            select(Bookmark).where(
                Bookmark.organization_id == ctx.organization.id,
                Bookmark.user_id == ctx.user.user_id,
                Bookmark.post_id == post_id,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        await ctx.db.delete(existing)
    return {"bookmarked": False}


@router.post("/posts/{post_id}/share", status_code=status.HTTP_201_CREATED)
async def share_post(
    post_id: UUID,
    payload: PostShareIn,
    ctx: TenantContext = Depends(get_tenant_context),
):
    post = (
        await ctx.db.execute(
            select(Post).where(Post.id == post_id, Post.organization_id == ctx.organization.id, Post.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if post is None or not await _can_user_view_post(ctx.db, ctx, post):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found.")
    ctx.db.add(
        PostShare(
            organization_id=ctx.organization.id,
            post_id=post_id,
            user_id=ctx.user.user_id,
            shared_note=payload.shared_note,
        )
    )
    post.shares_count += 1
    await ctx.db.flush()
    return {"shares_count": post.shares_count}


@router.post("/posts/{post_id}/report", status_code=status.HTTP_201_CREATED)
async def report_content(
    post_id: UUID,
    payload: PostReportIn,
    ctx: TenantContext = Depends(get_tenant_context),
):
    report = PostReport(
        organization_id=ctx.organization.id,
        reporter_id=ctx.user.user_id,
        target_type=payload.target_type,
        target_id=post_id,
        reason=payload.reason,
        details=payload.details,
    )
    ctx.db.add(report)
    await ctx.db.flush()
    return {"report_id": str(report.id), "status": report.status}


@router.get("/posts/{post_id}/comments", response_model=List[CommentOut])
async def list_comments(post_id: UUID, ctx: TenantContext = Depends(get_tenant_context)):
    post = (
        await ctx.db.execute(
            select(Post).where(Post.id == post_id, Post.organization_id == ctx.organization.id, Post.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if post is None or not await _can_user_view_post(ctx.db, ctx, post):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found.")

    rows = (
        await ctx.db.execute(
            select(Comment, UserProfile)
            .join(UserProfile, UserProfile.id == Comment.author_id)
            .where(Comment.post_id == post_id, Comment.deleted_at.is_(None))
            .order_by(Comment.created_at.asc())
        )
    ).all()
    return [
        CommentOut(
            id=c.id,
            post_id=c.post_id,
            author=AuthorSummary(
                id=u.id,
                full_name=u.full_name,
                username=u.username,
                avatar_url=u.avatar_url,
                designation=u.designation,
            ),
            parent_comment_id=c.parent_comment_id,
            content=c.content,
            is_edited=c.is_edited,
            moderation_status=c.moderation_status,
            created_at=c.created_at,
            updated_at=c.updated_at,
        )
        for c, u in rows
    ]


@router.post("/posts/{post_id}/comments", response_model=CommentOut, status_code=status.HTTP_201_CREATED)
async def create_comment(
    post_id: UUID,
    payload: CommentCreate,
    ctx: TenantContext = Depends(require_permission("social.post")),
):
    post = (
        await ctx.db.execute(
            select(Post).where(Post.id == post_id, Post.organization_id == ctx.organization.id, Post.deleted_at.is_(None))
        )
    ).scalar_one_or_none()
    if post is None or not await _can_user_view_post(ctx.db, ctx, post):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found.")

    if payload.parent_comment_id:
        parent = (
            await ctx.db.execute(
                select(Comment).where(
                    Comment.id == payload.parent_comment_id,
                    Comment.post_id == post_id,
                    Comment.deleted_at.is_(None),
                )
            )
        ).scalar_one_or_none()
        if parent is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Parent comment not found on this post.")

    recent_dup = (
        await ctx.db.execute(
            select(Comment)
            .where(
                Comment.post_id == post_id,
                Comment.author_id == ctx.user.user_id,
                Comment.content == payload.content,
                Comment.deleted_at.is_(None),
            )
            .order_by(Comment.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if recent_dup is not None:
        created = recent_dup.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        if (datetime.now(timezone.utc) - created) < timedelta(seconds=10):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Duplicate comment detected.")

    comment = Comment(
        organization_id=ctx.organization.id,
        post_id=post_id,
        author_id=ctx.user.user_id,
        parent_comment_id=payload.parent_comment_id,
        content=payload.content,
    )
    ctx.db.add(comment)
    post.comments_count += 1
    if post.author_id != ctx.user.user_id:
        ctx.db.add(
            Notification(
                organization_id=ctx.organization.id,
                recipient_id=post.author_id,
                actor_id=ctx.user.user_id,
                notification_type="comment",
                title=f"{ctx.user.profile.full_name} commented on your post",
                body=payload.content[:140],
                entity_type="post",
                entity_id=post.id,
            )
        )
    await ctx.db.flush()
    return CommentOut(
        id=comment.id,
        post_id=comment.post_id,
        author=AuthorSummary(
            id=ctx.user.profile.id,
            full_name=ctx.user.profile.full_name,
            username=ctx.user.profile.username,
            avatar_url=ctx.user.profile.avatar_url,
            designation=ctx.user.profile.designation,
        ),
        parent_comment_id=comment.parent_comment_id,
        content=comment.content,
        is_edited=comment.is_edited,
        moderation_status=comment.moderation_status,
        created_at=comment.created_at,
        updated_at=comment.updated_at,
    )


@router.patch("/comments/{comment_id}", response_model=CommentOut)
async def update_comment(
    comment_id: UUID,
    payload: CommentUpdate,
    ctx: TenantContext = Depends(get_tenant_context),
):
    comment = (
        await ctx.db.execute(
            select(Comment).where(
                Comment.id == comment_id,
                Comment.organization_id == ctx.organization.id,
                Comment.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if comment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Comment not found.")
    if comment.author_id != ctx.user.user_id and "content.moderate" not in ctx.permissions:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to edit this comment.")
    comment.content = payload.content
    comment.is_edited = True
    await ctx.db.flush()
    u = (await ctx.db.execute(select(UserProfile).where(UserProfile.id == comment.author_id))).scalar_one()
    return CommentOut(
        id=comment.id,
        post_id=comment.post_id,
        author=AuthorSummary(id=u.id, full_name=u.full_name, username=u.username, avatar_url=u.avatar_url, designation=u.designation),
        parent_comment_id=comment.parent_comment_id,
        content=comment.content,
        is_edited=comment.is_edited,
        moderation_status=comment.moderation_status,
        created_at=comment.created_at,
        updated_at=comment.updated_at,
    )


@router.delete("/comments/{comment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_comment(comment_id: UUID, ctx: TenantContext = Depends(get_tenant_context)):
    comment = (
        await ctx.db.execute(
            select(Comment).where(
                Comment.id == comment_id,
                Comment.organization_id == ctx.organization.id,
                Comment.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if comment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Comment not found.")
    if comment.author_id != ctx.user.user_id and "content.moderate" not in ctx.permissions:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to delete this comment.")
    comment.deleted_at = datetime.now(timezone.utc)
    post = (await ctx.db.execute(select(Post).where(Post.id == comment.post_id))).scalar_one_or_none()
    if post:
        post.comments_count = max(0, post.comments_count - 1)


@router.get("/hashtags/trending", response_model=List[HashtagOut])
async def trending_hashtags(
    limit: int = Query(default=15, ge=1, le=50),
    ctx: TenantContext = Depends(get_tenant_context),
):
    rows = (
        await ctx.db.execute(
            select(Hashtag)
            .where(Hashtag.organization_id == ctx.organization.id)
            .order_by(Hashtag.usage_count.desc())
            .limit(limit)
        )
    ).scalars().all()
    return [HashtagOut.model_validate(h) for h in rows]
