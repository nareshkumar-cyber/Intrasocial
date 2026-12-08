from datetime import datetime, timezone
from typing import List, Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.auth.dependencies import TenantContext, get_tenant_context, require_permission
from app.database.models import (
    CommunityMember,
    Event,
    EventRegistration,
    Notification,
    Poll,
    PollOption,
    PollVote,
)

router = APIRouter(tags=["events-and-polls"])


class EventCreate(BaseModel):
    title: str = Field(min_length=2, max_length=240)
    description: str = Field(default="", max_length=5000)
    location: str = Field(default="", max_length=255)
    meeting_url: str = Field(default="", max_length=1000)
    start_time: datetime
    end_time: datetime
    max_participants: Optional[int] = Field(default=None, ge=1)
    department_id: Optional[UUID] = None
    community_id: Optional[UUID] = None
    visibility: Literal["organization", "department", "community"] = "organization"


class EventUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=2, max_length=240)
    description: Optional[str] = None
    location: Optional[str] = None
    meeting_url: Optional[str] = None
    start_time: Optional[datetime] = None
    end_time: Optional[datetime] = None
    max_participants: Optional[int] = Field(default=None, ge=1)
    status: Optional[Literal["scheduled", "ongoing", "completed", "cancelled"]] = None


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    creator_id: UUID
    department_id: Optional[UUID] = None
    community_id: Optional[UUID] = None
    title: str
    description: str
    location: str
    meeting_url: str
    start_time: datetime
    end_time: datetime
    max_participants: Optional[int] = None
    visibility: str
    status: str
    registered_count: int = 0
    my_status: Optional[str] = None
    created_at: datetime


class EventFeedbackIn(BaseModel):
    rating: int = Field(ge=1, le=5)
    comment: str = Field(default="", max_length=2000)


class PollCreate(BaseModel):
    question: str = Field(min_length=3, max_length=400)
    options: List[str] = Field(min_length=2, max_length=10)
    allow_multiple_choices: bool = False
    expires_at: Optional[datetime] = None
    community_id: Optional[UUID] = None
    post_id: Optional[UUID] = None


class PollOptionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    option_text: str
    sort_order: int
    votes_count: int


class PollOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    creator_id: UUID
    question: str
    allow_multiple_choices: bool
    expires_at: Optional[datetime] = None
    is_closed: bool
    options: List[PollOptionOut] = []
    my_voted_option_ids: List[UUID] = []
    total_votes: int = 0
    created_at: datetime


class PollVoteIn(BaseModel):
    option_ids: List[UUID] = Field(min_length=1)


async def _can_view_event(ctx: TenantContext, ev: Event) -> bool:
    if ev.organization_id != ctx.organization.id:
        return False
    if ev.creator_id == ctx.user.user_id or ev.visibility == "organization":
        return True
    if ev.visibility == "department":
        return bool(ev.department_id and ev.department_id == ctx.member.department_id)
    if ev.visibility == "community" and ev.community_id:
        cm = (
            await ctx.db.execute(
                select(CommunityMember).where(
                    CommunityMember.community_id == ev.community_id,
                    CommunityMember.user_id == ctx.user.user_id,
                    CommunityMember.status == "active",
                )
            )
        ).scalar_one_or_none()
        return cm is not None
    return False


@router.post("/events", response_model=EventOut, status_code=status.HTTP_201_CREATED)
async def create_event(payload: EventCreate, ctx: TenantContext = Depends(get_tenant_context)):
    if payload.end_time <= payload.start_time:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="end_time must be after start_time.")
    ev = Event(
        organization_id=ctx.organization.id,
        creator_id=ctx.user.user_id,
        department_id=payload.department_id,
        community_id=payload.community_id,
        title=payload.title,
        description=payload.description,
        location=payload.location,
        meeting_url=payload.meeting_url,
        start_time=payload.start_time,
        end_time=payload.end_time,
        max_participants=payload.max_participants,
        visibility=payload.visibility,
    )
    ctx.db.add(ev)
    await ctx.db.flush()
    return EventOut.model_validate(ev)


@router.get("/events", response_model=List[EventOut])
async def list_events(ctx: TenantContext = Depends(get_tenant_context)):
    events = (
        await ctx.db.execute(
            select(Event)
            .where(Event.organization_id == ctx.organization.id)
            .order_by(Event.start_time.asc())
        )
    ).scalars().all()
    out: List[EventOut] = []
    for ev in events:
        if not await _can_view_event(ctx, ev):
            continue
        cnt = (
            await ctx.db.execute(
                select(func.count(EventRegistration.id)).where(
                    EventRegistration.event_id == ev.id,
                    EventRegistration.status.in_(["registered", "attended"]),
                )
            )
        ).scalar_one()
        my_reg = (
            await ctx.db.execute(
                select(EventRegistration.status).where(
                    EventRegistration.event_id == ev.id,
                    EventRegistration.user_id == ctx.user.user_id,
                )
            )
        ).scalar_one_or_none()
        item = EventOut.model_validate(ev)
        item.registered_count = int(cnt or 0)
        item.my_status = my_reg
        out.append(item)
    return out


@router.patch("/events/{event_id}", response_model=EventOut)
async def update_event(event_id: UUID, payload: EventUpdate, ctx: TenantContext = Depends(get_tenant_context)):
    ev = (
        await ctx.db.execute(
            select(Event).where(Event.id == event_id, Event.organization_id == ctx.organization.id)
        )
    ).scalar_one_or_none()
    if ev is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found.")
    if ev.creator_id != ctx.user.user_id and "event.manage" not in ctx.permissions:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to edit event.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(ev, k, v)
    await ctx.db.flush()
    return EventOut.model_validate(ev)


@router.delete("/events/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_event(event_id: UUID, ctx: TenantContext = Depends(get_tenant_context)):
    ev = (
        await ctx.db.execute(
            select(Event).where(Event.id == event_id, Event.organization_id == ctx.organization.id)
        )
    ).scalar_one_or_none()
    if ev is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found.")
    if ev.creator_id != ctx.user.user_id and "event.manage" not in ctx.permissions:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to delete event.")
    await ctx.db.delete(ev)


@router.post("/events/{event_id}/register")
async def register_for_event(event_id: UUID, ctx: TenantContext = Depends(get_tenant_context)):
    ev = (
        await ctx.db.execute(
            select(Event).where(Event.id == event_id, Event.organization_id == ctx.organization.id)
        )
    ).scalar_one_or_none()
    if ev is None or not await _can_view_event(ctx, ev):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found.")
    if ev.status == "cancelled":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Event is cancelled.")

    existing = (
        await ctx.db.execute(
            select(EventRegistration).where(
                EventRegistration.event_id == ev.id,
                EventRegistration.user_id == ctx.user.user_id,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        existing.status = "registered"
        await ctx.db.flush()
        return {"status": existing.status}

    current_count = (
        await ctx.db.execute(
            select(func.count(EventRegistration.id)).where(
                EventRegistration.event_id == ev.id,
                EventRegistration.status.in_(["registered", "attended"]),
            )
        )
    ).scalar_one()
    reg_status = "waitlisted" if (ev.max_participants and int(current_count) >= ev.max_participants) else "registered"
    ctx.db.add(
        EventRegistration(
            organization_id=ctx.organization.id,
            event_id=ev.id,
            user_id=ctx.user.user_id,
            status=reg_status,
        )
    )
    await ctx.db.flush()
    return {"status": reg_status}


@router.post("/events/{event_id}/check-in/{target_user_id}")
async def check_in_participant(
    event_id: UUID,
    target_user_id: UUID,
    ctx: TenantContext = Depends(require_permission("event.manage")),
):
    reg = (
        await ctx.db.execute(
            select(EventRegistration).where(
                EventRegistration.event_id == event_id,
                EventRegistration.organization_id == ctx.organization.id,
                EventRegistration.user_id == target_user_id,
            )
        )
    ).scalar_one_or_none()
    if reg is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Registration not found.")
    reg.status = "attended"
    reg.checked_in_at = datetime.now(timezone.utc)
    await ctx.db.flush()
    return {"status": "attended"}


@router.post("/events/{event_id}/feedback")
async def submit_event_feedback(
    event_id: UUID,
    payload: EventFeedbackIn,
    ctx: TenantContext = Depends(get_tenant_context),
):
    reg = (
        await ctx.db.execute(
            select(EventRegistration).where(
                EventRegistration.event_id == event_id,
                EventRegistration.organization_id == ctx.organization.id,
                EventRegistration.user_id == ctx.user.user_id,
            )
        )
    ).scalar_one_or_none()
    if reg is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="You must be registered to submit feedback.")
    reg.feedback_rating = payload.rating
    reg.feedback_comment = payload.comment
    await ctx.db.flush()
    return {"submitted": True}


# ---- Polls ----

async def _serialize_poll(ctx: TenantContext, poll: Poll) -> PollOut:
    options = (
        await ctx.db.execute(
            select(PollOption).where(PollOption.poll_id == poll.id).order_by(PollOption.sort_order.asc())
        )
    ).scalars().all()
    my_votes = (
        await ctx.db.execute(
            select(PollVote.option_id).where(
                PollVote.poll_id == poll.id,
                PollVote.user_id == ctx.user.user_id,
            )
        )
    ).scalars().all()
    total = sum(o.votes_count for o in options)
    return PollOut(
        id=poll.id,
        organization_id=poll.organization_id,
        creator_id=poll.creator_id,
        question=poll.question,
        allow_multiple_choices=poll.allow_multiple_choices,
        expires_at=poll.expires_at,
        is_closed=poll.is_closed,
        options=[PollOptionOut.model_validate(o) for o in options],
        my_voted_option_ids=list(my_votes),
        total_votes=total,
        created_at=poll.created_at,
    )


@router.post("/polls", response_model=PollOut, status_code=status.HTTP_201_CREATED)
async def create_poll(payload: PollCreate, ctx: TenantContext = Depends(require_permission("social.post"))):
    poll = Poll(
        organization_id=ctx.organization.id,
        creator_id=ctx.user.user_id,
        community_id=payload.community_id,
        post_id=payload.post_id,
        question=payload.question,
        allow_multiple_choices=payload.allow_multiple_choices,
        expires_at=payload.expires_at,
    )
    ctx.db.add(poll)
    await ctx.db.flush()
    for idx, opt_text in enumerate(payload.options):
        ctx.db.add(
            PollOption(
                organization_id=ctx.organization.id,
                poll_id=poll.id,
                option_text=opt_text.strip(),
                sort_order=idx,
            )
        )
    await ctx.db.flush()
    return await _serialize_poll(ctx, poll)


@router.get("/polls", response_model=List[PollOut])
async def list_polls(ctx: TenantContext = Depends(get_tenant_context)):
    polls = (
        await ctx.db.execute(
            select(Poll).where(Poll.organization_id == ctx.organization.id).order_by(Poll.created_at.desc())
        )
    ).scalars().all()
    return [await _serialize_poll(ctx, p) for p in polls]


@router.post("/polls/{poll_id}/vote", response_model=PollOut)
async def vote_poll(poll_id: UUID, payload: PollVoteIn, ctx: TenantContext = Depends(get_tenant_context)):
    poll = (
        await ctx.db.execute(
            select(Poll).where(Poll.id == poll_id, Poll.organization_id == ctx.organization.id)
        )
    ).scalar_one_or_none()
    if poll is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Poll not found.")
    poll_expires = poll.expires_at.replace(tzinfo=timezone.utc) if poll.expires_at and poll.expires_at.tzinfo is None else poll.expires_at
    if poll.is_closed or (poll_expires and poll_expires < datetime.now(timezone.utc)):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Poll is closed or expired.")
    if not poll.allow_multiple_choices and len(payload.option_ids) > 1:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Single-choice poll allows only one option.")

    existing_votes = (
        await ctx.db.execute(
            select(PollVote).where(PollVote.poll_id == poll.id, PollVote.user_id == ctx.user.user_id)
        )
    ).scalars().all()
    if existing_votes:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="You have already voted in this poll.")

    valid_options = {
        o.id: o
        for o in (await ctx.db.execute(select(PollOption).where(PollOption.poll_id == poll.id))).scalars().all()
    }
    for oid in set(payload.option_ids):
        if oid not in valid_options:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid poll option.")
        ctx.db.add(
            PollVote(
                organization_id=ctx.organization.id,
                poll_id=poll.id,
                option_id=oid,
                user_id=ctx.user.user_id,
            )
        )
        valid_options[oid].votes_count += 1

    await ctx.db.flush()
    return await _serialize_poll(ctx, poll)
