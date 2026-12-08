import hashlib
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from app.auth.dependencies import TenantContext, get_rls_db_session, get_tenant_context
from app.core.config import get_settings
from app.database.models import CommunityMember, FileAccessLog, OrganizationSettings, Resource
from app.resources.storage import scan_bytes_for_malware, storage_driver
from app.security.audit import record_audit_log

router = APIRouter(prefix="/resources", tags=["resources"])


class ResourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    uploader_id: UUID
    department_id: Optional[UUID] = None
    community_id: Optional[UUID] = None
    title: str
    description: str
    file_name: str
    storage_path: str
    storage_driver: str
    mime_type: str
    file_size_bytes: int
    sha256_hash: str
    visibility: str
    scan_status: str
    download_count: int
    created_at: datetime


async def _can_view_resource(ctx: TenantContext, res: Resource) -> bool:
    if res.organization_id != ctx.organization.id or res.deleted_at is not None:
        return False
    if res.uploader_id == ctx.user.user_id or res.visibility == "organization":
        return True
    if res.visibility == "department":
        return bool(res.department_id and res.department_id == ctx.member.department_id)
    if res.visibility == "community" and res.community_id:
        cm = (
            await ctx.db.execute(
                select(CommunityMember).where(
                    CommunityMember.community_id == res.community_id,
                    CommunityMember.user_id == ctx.user.user_id,
                    CommunityMember.status == "active",
                )
            )
        ).scalar_one_or_none()
        return cm is not None
    return False


@router.post("/upload", response_model=ResourceOut, status_code=status.HTTP_201_CREATED)
async def upload_resource(
    request: Request,
    file: UploadFile = File(...),
    title: str = Form(...),
    description: str = Form(default=""),
    visibility: Literal["organization", "department", "community", "private"] = Form(default="organization"),
    department_id: Optional[UUID] = Form(default=None),
    community_id: Optional[UUID] = Form(default=None),
    ctx: TenantContext = Depends(get_tenant_context),
):
    settings = get_settings()
    org_settings = (
        await ctx.db.execute(
            select(OrganizationSettings).where(OrganizationSettings.organization_id == ctx.organization.id)
        )
    ).scalar_one_or_none()

    allowed_types = set(org_settings.allowed_file_types) if org_settings else {
        "image/jpeg", "image/png", "image/webp", "application/pdf",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "video/mp4",
    }
    mime_type = file.content_type or "application/octet-stream"
    if mime_type not in allowed_types:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"File type '{mime_type}' is not allowed.")

    data = await file.read()
    size_bytes = len(data)
    max_mb = (org_settings.max_video_upload_mb if org_settings else settings.max_video_upload_size_mb) if mime_type.startswith("video/") else (org_settings.max_upload_mb if org_settings else settings.max_upload_size_mb)
    if size_bytes > max_mb * 1024 * 1024:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=f"File exceeds {max_mb} MiB limit.")

    if ctx.organization.storage_used_bytes + size_bytes > ctx.organization.storage_limit_bytes:
        raise HTTPException(status_code=status.HTTP_507_INSUFFICIENT_STORAGE, detail="Organization storage quota exceeded.")

    scan_status = scan_bytes_for_malware(data)
    if scan_status == "quarantined":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Upload blocked by malware scanner.")

    raw_name = Path(file.filename or "upload.bin").name
    safe_filename = re.sub(r"[^a-zA-Z0-9._-]", "_", raw_name) or "upload.bin"
    object_path = f"orgs/{ctx.organization.id}/resources/{uuid.uuid4()}_{safe_filename}"
    driver_used = await storage_driver.upload_bytes(object_path, data, mime_type)

    sha256 = hashlib.sha256(data).hexdigest()
    resource = Resource(
        organization_id=ctx.organization.id,
        uploader_id=ctx.user.user_id,
        department_id=department_id,
        community_id=community_id,
        title=title.strip() or safe_filename,
        description=description,
        file_name=safe_filename,
        storage_path=object_path,
        storage_driver=driver_used,
        mime_type=mime_type,
        file_size_bytes=size_bytes,
        sha256_hash=sha256,
        visibility=visibility,
        scan_status=scan_status,
    )
    ctx.db.add(resource)
    ctx.organization.storage_used_bytes += size_bytes
    await ctx.db.flush()

    ctx.db.add(
        FileAccessLog(
            organization_id=ctx.organization.id,
            resource_id=resource.id,
            user_id=ctx.user.user_id,
            action="upload",
            ip_address=request.client.host if request.client else None,
        )
    )
    await ctx.db.flush()
    return ResourceOut.model_validate(resource)


@router.get("", response_model=List[ResourceOut])
async def list_resources(
    community_id: Optional[UUID] = None,
    department_id: Optional[UUID] = None,
    ctx: TenantContext = Depends(get_tenant_context),
):
    stmt = select(Resource).where(
        Resource.organization_id == ctx.organization.id,
        Resource.deleted_at.is_(None),
    )
    if community_id:
        stmt = stmt.where(Resource.community_id == community_id)
    if department_id:
        stmt = stmt.where(Resource.department_id == department_id)
    rows = (await ctx.db.execute(stmt.order_by(Resource.created_at.desc()))).scalars().all()
    return [ResourceOut.model_validate(r) for r in rows if await _can_view_resource(ctx, r)]


@router.get("/{resource_id}/signed-url")
async def get_resource_signed_url(
    resource_id: UUID,
    request: Request,
    ctx: TenantContext = Depends(get_tenant_context),
):
    res = (
        await ctx.db.execute(
            select(Resource).where(
                Resource.id == resource_id,
                Resource.organization_id == ctx.organization.id,
                Resource.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if res is None or not await _can_view_resource(ctx, res):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resource not found or access denied.")
    if res.scan_status == "quarantined":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Quarantined files cannot be downloaded.")

    settings = get_settings()
    if res.storage_driver == "local":
        dl_token = storage_driver.create_local_download_token(str(res.id), expires_in=settings.signed_url_expiry_seconds)
        signed_url = f"{settings.api_v1_prefix}/resources/{res.id}/file?token={dl_token}"
    else:
        signed_url = await storage_driver.create_signed_url(
            res.storage_path,
            driver=res.storage_driver,
            expires_in=settings.signed_url_expiry_seconds,
        )
    res.download_count += 1
    ctx.db.add(
        FileAccessLog(
            organization_id=ctx.organization.id,
            resource_id=res.id,
            user_id=ctx.user.user_id,
            action="signed_url_issued",
            ip_address=request.client.host if request.client else None,
        )
    )
    await ctx.db.flush()
    return {"signed_url": signed_url, "expires_in": settings.signed_url_expiry_seconds}


@router.get("/{resource_id}/file")
async def download_local_resource(
    resource_id: UUID,
    token: str = Query(..., min_length=10),
    db=Depends(get_rls_db_session),
):
    """Serve a locally stored file via a short-lived HMAC-signed download token."""
    if not storage_driver.verify_local_download_token(str(resource_id), token):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired download token.")
    res = (
        await db.execute(
            select(Resource).where(
                Resource.id == resource_id,
                Resource.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if res is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resource not found.")
    if res.scan_status == "quarantined":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Quarantined files cannot be downloaded.")
    if res.storage_driver != "local":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Resource is not stored locally.")

    data = storage_driver.read_local_bytes(res.storage_path)
    return Response(
        content=data,
        media_type=res.mime_type or "application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{res.file_name}"'},
    )


@router.delete("/{resource_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_resource(
    resource_id: UUID,
    request: Request,
    ctx: TenantContext = Depends(get_tenant_context),
):
    res = (
        await ctx.db.execute(
            select(Resource).where(
                Resource.id == resource_id,
                Resource.organization_id == ctx.organization.id,
                Resource.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if res is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Resource not found.")
    if res.uploader_id != ctx.user.user_id and "resource.manage" not in ctx.permissions:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to delete resource.")

    await storage_driver.delete_object(res.storage_path, driver=res.storage_driver)
    res.deleted_at = datetime.now(timezone.utc)
    ctx.organization.storage_used_bytes = max(0, ctx.organization.storage_used_bytes - res.file_size_bytes)
    ctx.db.add(
        FileAccessLog(
            organization_id=ctx.organization.id,
            resource_id=res.id,
            user_id=ctx.user.user_id,
            action="delete",
            ip_address=request.client.host if request.client else None,
        )
    )
    await record_audit_log(
        ctx.db,
        action="resource.deleted",
        actor_user_id=ctx.user.user_id,
        organization_id=ctx.organization.id,
        target_type="resource",
        target_id=res.id,
    )
