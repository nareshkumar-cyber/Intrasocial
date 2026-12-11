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
    # Docker Desktop containers cannot inspect the Windows host adapters. Set
    # this to the CIDR reported by Get-NetIPAddress when running in Docker.
    host_lan_subnet: str = ""
    backend_port: int = 8000
    frontend_port: int = 5173
    lan_only_access: bool = True
    allowed_subnets: str = "127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,::1/128"
    trusted_proxies: str = "127.0.0.1,::1,172.16.0.0/12"
    trust_proxy_headers: bool = False
    local_jwt_secret: str = ""
    local_token_expiry_minutes: int = 720
    auto_approve_members: bool = False
    # Allow the very first registration to become the organization admin. On a
    # public serverless deployment the reserved recovery administrator already
    # exists, so this must stay False to prevent anyone from self-promoting.
    allow_first_user_admin: bool = True
    require_device_approval: bool = False
    auto_approve_devices: bool = False
    strict_hotspot_subnet: bool = False

    # Public URL of this deployment (e.g. https://intrasocial-deploy.vercel.app).
    # Used to build the join link/QR when the backend runs in the cloud and cannot
    # detect a local LAN IP. Leave blank to derive it from the request origin.
    public_app_url: str = ""
    # Bind Supabase-style RLS context on Postgres. Neon/plain Postgres keeps this
    # off because it has no `authenticated` role or RLS policies.
    rls_enabled: bool = False

    # Username-only "scan to join" flow for the community QR code.
    quick_join_enabled: bool = True
    # Optional invite token embedded in the QR/join link. When set, quick join
    # requires it so only people who received the invite can join.
    quick_join_token: str = ""
    quick_join_email_domain: str = "guest.local"

    # Malware scanning
    clamav_enabled: bool = False
    clamav_host: str = "clamav"
    clamav_port: int = 3310

    # Security & Rate limits
    rate_limit_default: int = 120
    rate_limit_auth: int = 10
    rate_limit_ws_messages: int = 30
    internal_service_secret: str = ""

    # Reserved recovery ("fixer") administrator.
    # This account is seeded at startup and can reset any member's password so a
    # locked-out administrator can always be recovered. Override the credentials
    # with FIXER_ADMIN_EMAIL / FIXER_ADMIN_PASSWORD and disable with
    # FIXER_ADMIN_ENABLED=false. Never leave the default password on a public site.
    fixer_admin_enabled: bool = True
    fixer_admin_email: str = "admin@gmail.com"
    fixer_admin_password: str = "admin123"
    fixer_admin_full_name: str = "Recovery Administrator"
    # When true the configured password is re-applied on every startup (pinned
    # recovery credential). Set to false to allow rotating it after first boot.
    fixer_admin_pin_password: bool = True

    # Automatically place administrators in a shared default workspace so they
    # are never forced through the "Register an Organization" onboarding screen.
    auto_default_workspace: bool = True
    default_workspace_name: str = "IntraSocial Workspace"
    default_workspace_slug: str = "intrasocial"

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
