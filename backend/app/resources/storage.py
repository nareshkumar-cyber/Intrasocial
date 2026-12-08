import hashlib
import hmac
import os
import socket
import time
from pathlib import Path
from typing import Optional
import httpx
from fastapi import HTTPException, status

from app.core.config import get_settings
from app.core.security import get_local_jwt_secret


class StorageDriver:
    """Handles private object uploads, signed URLs, and deletions for local LAN, Supabase Storage, or MinIO S3."""

    def _resolve_local_path(self, object_path: str) -> Path:
        settings = get_settings()
        upload_dir = "/tmp/intrasocial_uploads" if os.getenv("VERCEL") else settings.local_upload_dir
        base_dir = Path(upload_dir).resolve()
        base_dir.mkdir(parents=True, exist_ok=True)
        cleaned = object_path.lstrip("/\\")
        target = (base_dir / cleaned).resolve()
        if base_dir not in target.parents and target != base_dir:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid storage path.")
        return target

    def create_local_download_token(self, resource_id: str, expires_in: int = 300) -> str:
        exp = int(time.time()) + expires_in
        msg = f"{resource_id}:{exp}".encode("utf-8")
        sig = hmac.new(get_local_jwt_secret().encode("utf-8"), msg, hashlib.sha256).hexdigest()
        return f"{exp}.{sig}"

    def verify_local_download_token(self, resource_id: str, token: str) -> bool:
        try:
            exp_s, sig = token.split(".", 1)
            exp = int(exp_s)
        except (ValueError, TypeError):
            return False
        if exp < int(time.time()):
            return False
        msg = f"{resource_id}:{exp}".encode("utf-8")
        expected = hmac.new(get_local_jwt_secret().encode("utf-8"), msg, hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig, expected)

    def read_local_bytes(self, object_path: str) -> bytes:
        target = self._resolve_local_path(object_path)
        if not target.is_file():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stored file not found.")
        return target.read_bytes()

    def _get_s3_client(self):
        import boto3
        from botocore.config import Config as BotoConfig

        settings = get_settings()
        return boto3.client(
            "s3",
            endpoint_url=settings.minio_endpoint,
            aws_access_key_id=settings.minio_root_user,
            aws_secret_access_key=settings.minio_root_password,
            region_name=settings.minio_region,
            config=BotoConfig(signature_version="s3v4"),
        )

    async def upload_bytes(self, object_path: str, data: bytes, mime_type: str) -> str:
        settings = get_settings()
        if not settings.is_storage_configured:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Object storage is not configured (configure Supabase Storage or MinIO in .env).",
            )

        if settings.storage_driver == "local":
            target = self._resolve_local_path(object_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            return "local"

        if settings.storage_driver == "supabase":
            url = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/{settings.supabase_storage_bucket}/{object_path}"
            headers = {
                "Authorization": f"Bearer {settings.supabase_service_role_key}",
                "Content-Type": mime_type,
                "x-upsert": "false",
            }
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(url, content=data, headers=headers)
                if resp.status_code >= 400:
                    raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Supabase Storage upload failed.")
            return "supabase"

        client = self._get_s3_client()
        client.put_object(
            Bucket=settings.minio_bucket,
            Key=object_path,
            Body=data,
            ContentType=mime_type,
        )
        return "minio"

    async def create_signed_url(self, object_path: str, driver: str, expires_in: int = 300) -> str:
        settings = get_settings()
        if not settings.is_storage_configured:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Object storage is not configured.",
            )

        if driver == "local":
            # Signed URL is built by router with resource_id; fallback path here
            return f"/api/v1/resources/local?path={object_path}"

        if driver == "supabase":
            url = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/sign/{settings.supabase_storage_bucket}/{object_path}"
            headers = {"Authorization": f"Bearer {settings.supabase_service_role_key}"}
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(url, json={"expiresIn": expires_in}, headers=headers)
                if resp.status_code >= 400:
                    raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Failed to issue signed URL.")
                signed_path = resp.json().get("signedURL", "")
                return f"{settings.supabase_url.rstrip('/')}/storage/v1{signed_path}"

        client = self._get_s3_client()
        signed_url = client.generate_presigned_url(
            "get_object",
            Params={"Bucket": settings.minio_bucket, "Key": object_path},
            ExpiresIn=expires_in,
        )
        if settings.minio_public_endpoint and settings.minio_endpoint:
            signed_url = signed_url.replace(settings.minio_endpoint, settings.minio_public_endpoint, 1)
        return signed_url

    async def delete_object(self, object_path: str, driver: str) -> None:
        settings = get_settings()
        if not settings.is_storage_configured:
            return
        if driver == "local":
            target = self._resolve_local_path(object_path)
            if target.is_file():
                target.unlink()
            return

        if driver == "supabase":
            url = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/{settings.supabase_storage_bucket}/{object_path}"
            headers = {"Authorization": f"Bearer {settings.supabase_service_role_key}"}
            async with httpx.AsyncClient(timeout=10.0) as client:
                await client.delete(url, headers=headers)
            return
        client = self._get_s3_client()
        client.delete_object(Bucket=settings.minio_bucket, Key=object_path)


def scan_bytes_for_malware(data: bytes) -> str:
    """Scan uploaded bytes with ClamAV INSTREAM protocol if enabled."""
    settings = get_settings()
    if not settings.clamav_enabled:
        return "skipped_unconfigured"
    try:
        with socket.create_connection((settings.clamav_host, settings.clamav_port), timeout=10) as sock:
            sock.sendall(b"zINSTREAM\x00")
            chunk_size = 8192
            for i in range(0, len(data), chunk_size):
                chunk = data[i : i + chunk_size]
                sock.sendall(len(chunk).to_bytes(4, "big") + chunk)
            sock.sendall((0).to_bytes(4, "big"))
            response = sock.recv(1024).decode("utf-8", errors="ignore")
            if "FOUND" in response:
                return "quarantined"
            if "OK" in response:
                return "clean"
            return "pending"
    except OSError:
        return "pending"


storage_driver = StorageDriver()
