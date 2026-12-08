-- ============================================================================
-- IntraSocial Migration 0007: Local LAN Auth & Private Membership Roles
-- Adds password_hash and lan_role to users_profiles for offline/hotspot auth.
-- ============================================================================

ALTER TABLE public.users_profiles
    ADD COLUMN IF NOT EXISTS password_hash TEXT,
    ADD COLUMN IF NOT EXISTS lan_role VARCHAR(32) NOT NULL DEFAULT 'approved_member';

CREATE INDEX IF NOT EXISTS idx_users_profiles_lan_role
    ON public.users_profiles(lan_role);
