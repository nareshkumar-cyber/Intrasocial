-- Additive V2 performance indexes.  Safe on populated databases and does not
-- alter or delete existing users, posts, reactions, comments, or media.

CREATE INDEX IF NOT EXISTS idx_user_sessions_active_last_seen
    ON public.user_sessions (user_id, last_active_at DESC)
    WHERE is_active = true AND revoked_at IS NULL;

CREATE INDEX IF NOT EXISTS idx_authorized_devices_active_last_seen
    ON public.authorized_devices (status, last_seen_at DESC);

CREATE INDEX IF NOT EXISTS idx_reactions_post_lookup
    ON public.reactions (organization_id, target_type, target_id, user_id);

CREATE INDEX IF NOT EXISTS idx_post_media_post_order
    ON public.post_media (post_id, sort_order);
