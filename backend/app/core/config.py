from functools import lru_cache
from typing import List
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables without insecure defaults."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "IntraSocial"
    intrasocial_env: str = "development"
    deployment_mode: str = "hybrid"
    api_v1_prefix: str = "/api/v1"

    # CORS
    cors_allow_origins: str = "http://localhost:5173,http://localhost:3000"

    # Database (must be supplied via environment for live DB operations)
    database_url: str = ""
    database_sync_url: str = ""

    # Supabase Auth & Storage
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""
    supabase_jwt_secret: str = ""
    supabase_jwks_url: str = ""
    supabase_storage_bucket: str = "intrasocial-private"
    jwt_audience: str = "authenticated"

    # Redis & Celery
    redis_url: str = ""
    celery_broker_url: str = ""
    celery_result_backend: str = ""

    # Object Storage
    storage_driver: str = "local"
    local_upload_dir: str = "./uploads"
    minio_endpoint: str = ""
    minio_public_endpoint: str = ""
    minio_root_user: str = ""
    minio_root_password: str = ""
    minio_bucket: str = "intrasocial-private"
    minio_region: str = "us-east-1"
    max_upload_size_mb: int = 50
    max_video_upload_size_mb: int = 250
    signed_url_expiry_seconds: int = 300

    # LAN, Hotspot & Private Network Security
    host_lan_ip: str = ""
    backend_port: int = 8000
    frontend_port: int = 5173
    lan_only_access: bool = True
    allowed_subnets: str = "127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,::1/128"
    trusted_proxies: str = "127.0.0.1,::1,172.16.0.0/12"
    trust_proxy_headers: bool = False
    local_jwt_secret: str = ""
    local_token_expiry_minutes: int = 720
    auto_approve_members: bool = False
    require_device_approval: bool = False
    auto_approve_devices: bool = False
    strict_hotspot_subnet: bool = False

    # Malware scanning
    clamav_enabled: bool = False
    clamav_host: str = "clamav"
    clamav_port: int = 3310

    # Security & Rate limits
    rate_limit_default: int = 120
    rate_limit_auth: int = 10
    rate_limit_ws_messages: int = 30
    internal_service_secret: str = ""

    # AI Engine
    ai_engine_url: str = ""
    embedding_dimension: int = 384

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.cors_allow_origins.split(",") if o.strip()]

    @property
    def is_database_configured(self) -> bool:
        return bool(self.database_url) and "CHANGE_ME" not in self.database_url

    @property
    def is_supabase_auth_configured(self) -> bool:
        return bool(self.supabase_url and (self.supabase_jwt_secret or self.supabase_jwks_url))

    @property
    def is_redis_configured(self) -> bool:
        return bool(self.redis_url) and "CHANGE_ME" not in self.redis_url

    @property
    def is_storage_configured(self) -> bool:
        if self.storage_driver == "local":
            return True
        if self.storage_driver == "supabase":
            return bool(self.supabase_url and self.supabase_service_role_key)
        return bool(
            self.minio_endpoint
            and self.minio_root_user
            and self.minio_root_password
            and "CHANGE_ME" not in self.minio_root_password
        )

    @property
    def allowed_subnets_list(self) -> List[str]:
        return [s.strip() for s in self.allowed_subnets.split(",") if s.strip()]

    @property
    def trusted_proxies_list(self) -> List[str]:
        return [p.strip() for p in self.trusted_proxies.split(",") if p.strip()]

    @property
    def is_ai_engine_configured(self) -> bool:
        return bool(self.ai_engine_url)


@lru_cache
def get_settings() -> Settings:
    return Settings()
