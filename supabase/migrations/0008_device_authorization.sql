-- ============================================================================
-- IntraSocial Migration 0008: Device Registration & Authorization Database
-- ============================================================================

CREATE TABLE IF NOT EXISTS public.authorized_devices (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.users_profiles(id) ON DELETE CASCADE,
    device_identifier VARCHAR(128) NOT NULL,
    device_name VARCHAR(200) NOT NULL DEFAULT 'LAN Device',
    device_type VARCHAR(40) NOT NULL DEFAULT 'browser',
    user_agent TEXT NOT NULL DEFAULT '',
    last_ip_address VARCHAR(64),
    status VARCHAR(32) NOT NULL DEFAULT 'pending',
    approved_by UUID REFERENCES public.users_profiles(id) ON DELETE SET NULL,
    approved_at TIMESTAMPTZ,
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (user_id, device_identifier)
);

CREATE INDEX IF NOT EXISTS idx_authorized_devices_status
    ON public.authorized_devices(status);

CREATE INDEX IF NOT EXISTS idx_authorized_devices_user
    ON public.authorized_devices(user_id);
