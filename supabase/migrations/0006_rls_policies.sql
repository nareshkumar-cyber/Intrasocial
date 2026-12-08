-- ============================================================================
-- Migration 0006: RBAC Helper Functions & Mandatory Row-Level Security (RLS)
-- ============================================================================

-- 1. Security-definer helper functions to avoid recursive RLS lookups
CREATE OR REPLACE FUNCTION app.is_platform_super_admin()
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.users_profiles p
        WHERE p.id = app.current_user_id()
          AND p.is_platform_super_admin = true
          AND p.account_status = 'active'
    );
$$;

CREATE OR REPLACE FUNCTION app.has_support_grant(p_org_id UUID)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.support_access_grants g
        WHERE g.organization_id = p_org_id
          AND g.super_admin_user_id = app.current_user_id()
          AND g.revoked_at IS NULL
          AND g.expires_at > now()
    );
$$;

CREATE OR REPLACE FUNCTION app.is_org_member(p_org_id UUID)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.organization_members m
        JOIN public.organizations o ON o.id = m.organization_id
        WHERE m.organization_id = p_org_id
          AND m.user_id = app.current_user_id()
          AND m.status = 'active'
          AND o.is_active = true
    );
$$;

CREATE OR REPLACE FUNCTION app.user_org_department_id(p_org_id UUID)
RETURNS UUID
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT m.department_id
    FROM public.organization_members m
    WHERE m.organization_id = p_org_id
      AND m.user_id = app.current_user_id()
      AND m.status = 'active'
    LIMIT 1;
$$;

CREATE OR REPLACE FUNCTION app.has_org_permission(p_org_id UUID, p_perm_key TEXT)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.organization_members m
        JOIN public.role_permissions rp ON rp.role_id = m.role_id
        JOIN public.permissions perm ON perm.id = rp.permission_id
        WHERE m.organization_id = p_org_id
          AND m.user_id = app.current_user_id()
          AND m.status = 'active'
          AND perm.key = p_perm_key
    );
$$;

CREATE OR REPLACE FUNCTION app.is_community_member(p_community_id UUID)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.community_members cm
        WHERE cm.community_id = p_community_id
          AND cm.user_id = app.current_user_id()
          AND cm.status = 'active'
    );
$$;

CREATE OR REPLACE FUNCTION app.is_community_moderator(p_community_id UUID)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.community_members cm
        WHERE cm.community_id = p_community_id
          AND cm.user_id = app.current_user_id()
          AND cm.status = 'active'
          AND cm.role IN ('admin', 'moderator')
    );
$$;

CREATE OR REPLACE FUNCTION app.can_access_community(p_org_id UUID, p_community_id UUID)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT app.is_org_member(p_org_id) AND EXISTS (
        SELECT 1
        FROM public.communities c
        WHERE c.id = p_community_id
          AND c.organization_id = p_org_id
          AND (
              c.visibility = 'public'
              OR app.is_community_member(c.id)
              OR app.has_org_permission(p_org_id, 'community.manage_all')
          )
    );
$$;

CREATE OR REPLACE FUNCTION app.can_view_resource_scope(
    p_org_id UUID,
    p_visibility TEXT,
    p_owner_id UUID,
    p_dept_id UUID,
    p_community_id UUID
)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT app.is_org_member(p_org_id) AND (
        p_owner_id = app.current_user_id()
        OR (p_visibility = 'organization')
        OR (p_visibility = 'department' AND p_dept_id IS NOT NULL AND p_dept_id = app.user_org_department_id(p_org_id))
        OR (p_visibility = 'community' AND p_community_id IS NOT NULL AND app.is_community_member(p_community_id))
        OR (p_visibility = 'followers' AND EXISTS (
            SELECT 1 FROM public.user_follows f
            WHERE f.organization_id = p_org_id
              AND f.follower_id = app.current_user_id()
              AND f.following_id = p_owner_id
        ))
    );
$$;

CREATE OR REPLACE FUNCTION app.is_conversation_member(p_conv_id UUID)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.conversation_members cm
        WHERE cm.conversation_id = p_conv_id
          AND cm.user_id = app.current_user_id()
    );
$$;

-- 2. Enable and Force RLS on all exposed tables
ALTER TABLE public.users_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.organizations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.organization_domains ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.departments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.roles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.permissions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.role_permissions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.organization_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.organization_invitations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.organization_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.user_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.support_access_grants ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.user_follows ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.communities ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.community_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.community_invitations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.posts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.community_posts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.post_media ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.comments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.reactions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.bookmarks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.hashtags ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.post_hashtags ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.post_shares ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.post_reports ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.user_blocks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.conversation_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.message_attachments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.message_receipts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.notifications ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.notification_preferences ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.event_registrations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.polls ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.poll_options ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.poll_votes ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.resources ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.file_access_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.knowledge_sources ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.document_chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ai_conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ai_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ai_citations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.moderation_results ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.moderation_appeals ENABLE ROW LEVEL SECURITY;

-- 3. Explicit Policies: Profiles & Orgs
CREATE POLICY users_profiles_select ON public.users_profiles FOR SELECT TO authenticated
    USING (
        id = app.current_user_id()
        OR app.is_platform_super_admin()
        OR EXISTS (
            SELECT 1
            FROM public.organization_members m1
            JOIN public.organization_members m2 ON m1.organization_id = m2.organization_id
            WHERE m1.user_id = app.current_user_id() AND m1.status = 'active'
              AND m2.user_id = users_profiles.id AND m2.status = 'active'
        )
    );
CREATE POLICY users_profiles_insert ON public.users_profiles FOR INSERT TO authenticated
    WITH CHECK (id = app.current_user_id());
CREATE POLICY users_profiles_update ON public.users_profiles FOR UPDATE TO authenticated
    USING (id = app.current_user_id())
    WITH CHECK (id = app.current_user_id());
CREATE POLICY users_profiles_delete ON public.users_profiles FOR DELETE TO authenticated
    USING (id = app.current_user_id());

CREATE POLICY organizations_select ON public.organizations FOR SELECT TO authenticated
    USING (app.is_org_member(id) OR app.is_platform_super_admin());
CREATE POLICY organizations_insert ON public.organizations FOR INSERT TO authenticated
    WITH CHECK (created_by = app.current_user_id());
CREATE POLICY organizations_update ON public.organizations FOR UPDATE TO authenticated
    USING (app.has_org_permission(id, 'org.manage') OR app.is_platform_super_admin())
    WITH CHECK (app.has_org_permission(id, 'org.manage') OR app.is_platform_super_admin());
CREATE POLICY organizations_delete ON public.organizations FOR DELETE TO authenticated
    USING (app.is_platform_super_admin());

CREATE POLICY org_domains_select ON public.organization_domains FOR SELECT TO authenticated
    USING (app.is_org_member(organization_id));
CREATE POLICY org_domains_insert ON public.organization_domains FOR INSERT TO authenticated
    WITH CHECK (app.has_org_permission(organization_id, 'org.manage'));
CREATE POLICY org_domains_update ON public.organization_domains FOR UPDATE TO authenticated
    USING (app.has_org_permission(organization_id, 'org.manage'));
CREATE POLICY org_domains_delete ON public.organization_domains FOR DELETE TO authenticated
    USING (app.has_org_permission(organization_id, 'org.manage'));

CREATE POLICY departments_select ON public.departments FOR SELECT TO authenticated
    USING (app.is_org_member(organization_id));
CREATE POLICY departments_insert ON public.departments FOR INSERT TO authenticated
    WITH CHECK (app.has_org_permission(organization_id, 'dept.manage'));
CREATE POLICY departments_update ON public.departments FOR UPDATE TO authenticated
    USING (app.has_org_permission(organization_id, 'dept.manage'));
CREATE POLICY departments_delete ON public.departments FOR DELETE TO authenticated
    USING (app.has_org_permission(organization_id, 'dept.manage'));

CREATE POLICY roles_select ON public.roles FOR SELECT TO authenticated
    USING (organization_id IS NULL OR app.is_org_member(organization_id));
CREATE POLICY roles_insert ON public.roles FOR INSERT TO authenticated
    WITH CHECK (organization_id IS NOT NULL AND app.has_org_permission(organization_id, 'role.manage'));
CREATE POLICY roles_update ON public.roles FOR UPDATE TO authenticated
    USING (organization_id IS NOT NULL AND NOT is_system AND app.has_org_permission(organization_id, 'role.manage'));
CREATE POLICY roles_delete ON public.roles FOR DELETE TO authenticated
    USING (organization_id IS NOT NULL AND NOT is_system AND app.has_org_permission(organization_id, 'role.manage'));

CREATE POLICY permissions_select ON public.permissions FOR SELECT TO authenticated USING (true);
CREATE POLICY role_permissions_select ON public.role_permissions FOR SELECT TO authenticated USING (true);
CREATE POLICY role_permissions_write ON public.role_permissions FOR ALL TO authenticated
    USING (EXISTS (SELECT 1 FROM public.roles r WHERE r.id = role_id AND r.organization_id IS NOT NULL AND app.has_org_permission(r.organization_id, 'role.manage')))
    WITH CHECK (EXISTS (SELECT 1 FROM public.roles r WHERE r.id = role_id AND r.organization_id IS NOT NULL AND app.has_org_permission(r.organization_id, 'role.manage')));

CREATE POLICY org_members_select ON public.organization_members FOR SELECT TO authenticated
    USING (app.is_org_member(organization_id) OR user_id = app.current_user_id() OR app.has_support_grant(organization_id));
CREATE POLICY org_members_insert ON public.organization_members FOR INSERT TO authenticated
    WITH CHECK (app.has_org_permission(organization_id, 'member.manage') OR user_id = app.current_user_id());
CREATE POLICY org_members_update ON public.organization_members FOR UPDATE TO authenticated
    USING (app.has_org_permission(organization_id, 'member.manage'));
CREATE POLICY org_members_delete ON public.organization_members FOR DELETE TO authenticated
    USING (app.has_org_permission(organization_id, 'member.manage') OR user_id = app.current_user_id());

CREATE POLICY org_invites_select ON public.organization_invitations FOR SELECT TO authenticated
    USING (app.has_org_permission(organization_id, 'member.manage'));
CREATE POLICY org_invites_insert ON public.organization_invitations FOR INSERT TO authenticated
    WITH CHECK (app.has_org_permission(organization_id, 'member.manage'));
CREATE POLICY org_invites_update ON public.organization_invitations FOR UPDATE TO authenticated
    USING (app.has_org_permission(organization_id, 'member.manage'));
CREATE POLICY org_invites_delete ON public.organization_invitations FOR DELETE TO authenticated
    USING (app.has_org_permission(organization_id, 'member.manage'));

CREATE POLICY org_settings_select ON public.organization_settings FOR SELECT TO authenticated
    USING (app.is_org_member(organization_id));
CREATE POLICY org_settings_insert ON public.organization_settings FOR INSERT TO authenticated
    WITH CHECK (app.has_org_permission(organization_id, 'org.manage'));
CREATE POLICY org_settings_update ON public.organization_settings FOR UPDATE TO authenticated
    USING (app.has_org_permission(organization_id, 'org.manage'));
CREATE POLICY org_settings_delete ON public.organization_settings FOR DELETE TO authenticated
    USING (false);

CREATE POLICY user_sessions_select ON public.user_sessions FOR SELECT TO authenticated
    USING (user_id = app.current_user_id());
CREATE POLICY user_sessions_insert ON public.user_sessions FOR INSERT TO authenticated
    WITH CHECK (user_id = app.current_user_id());
CREATE POLICY user_sessions_update ON public.user_sessions FOR UPDATE TO authenticated
    USING (user_id = app.current_user_id());
CREATE POLICY user_sessions_delete ON public.user_sessions FOR DELETE TO authenticated
    USING (user_id = app.current_user_id());

CREATE POLICY support_grants_select ON public.support_access_grants FOR SELECT TO authenticated
    USING (app.has_org_permission(organization_id, 'org.manage') OR super_admin_user_id = app.current_user_id());
CREATE POLICY support_grants_insert ON public.support_access_grants FOR INSERT TO authenticated
    WITH CHECK (app.has_org_permission(organization_id, 'org.manage'));
CREATE POLICY support_grants_update ON public.support_access_grants FOR UPDATE TO authenticated
    USING (app.has_org_permission(organization_id, 'org.manage'));
CREATE POLICY support_grants_delete ON public.support_access_grants FOR DELETE TO authenticated
    USING (app.has_org_permission(organization_id, 'org.manage'));

CREATE POLICY audit_logs_select ON public.audit_logs FOR SELECT TO authenticated
    USING (
        (organization_id IS NOT NULL AND app.has_org_permission(organization_id, 'audit.view'))
        OR (organization_id IS NULL AND app.is_platform_super_admin())
    );
CREATE POLICY audit_logs_insert ON public.audit_logs FOR INSERT TO authenticated
    WITH CHECK (actor_user_id = app.current_user_id() OR actor_user_id IS NULL);
CREATE POLICY audit_logs_update ON public.audit_logs FOR UPDATE TO authenticated USING (false);
CREATE POLICY audit_logs_delete ON public.audit_logs FOR DELETE TO authenticated USING (false);

-- 4. Explicit Policies: Social & Communities
CREATE POLICY user_follows_select ON public.user_follows FOR SELECT TO authenticated
    USING (app.is_org_member(organization_id));
CREATE POLICY user_follows_insert ON public.user_follows FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id) AND follower_id = app.current_user_id());
CREATE POLICY user_follows_update ON public.user_follows FOR UPDATE TO authenticated USING (false);
CREATE POLICY user_follows_delete ON public.user_follows FOR DELETE TO authenticated
    USING (app.is_org_member(organization_id) AND follower_id = app.current_user_id());

CREATE POLICY communities_select ON public.communities FOR SELECT TO authenticated
    USING (app.can_access_community(organization_id, id));
CREATE POLICY communities_insert ON public.communities FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id) AND created_by = app.current_user_id());
CREATE POLICY communities_update ON public.communities FOR UPDATE TO authenticated
    USING (app.is_community_moderator(id) OR app.has_org_permission(organization_id, 'community.manage_all'));
CREATE POLICY communities_delete ON public.communities FOR DELETE TO authenticated
    USING (app.has_org_permission(organization_id, 'community.manage_all'));

CREATE POLICY community_members_select ON public.community_members FOR SELECT TO authenticated
    USING (app.can_access_community(organization_id, community_id));
CREATE POLICY community_members_insert ON public.community_members FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id) AND (user_id = app.current_user_id() OR app.is_community_moderator(community_id)));
CREATE POLICY community_members_update ON public.community_members FOR UPDATE TO authenticated
    USING (app.is_community_moderator(community_id) OR app.has_org_permission(organization_id, 'community.manage_all'));
CREATE POLICY community_members_delete ON public.community_members FOR DELETE TO authenticated
    USING (user_id = app.current_user_id() OR app.is_community_moderator(community_id) OR app.has_org_permission(organization_id, 'community.manage_all'));

CREATE POLICY community_invites_select ON public.community_invitations FOR SELECT TO authenticated
    USING (app.is_org_member(organization_id) AND (invitee_id = app.current_user_id() OR inviter_id = app.current_user_id() OR app.is_community_moderator(community_id)));
CREATE POLICY community_invites_insert ON public.community_invitations FOR INSERT TO authenticated
    WITH CHECK (app.is_community_member(community_id) AND inviter_id = app.current_user_id());
CREATE POLICY community_invites_update ON public.community_invitations FOR UPDATE TO authenticated
    USING (invitee_id = app.current_user_id() OR app.is_community_moderator(community_id));
CREATE POLICY community_invites_delete ON public.community_invitations FOR DELETE TO authenticated
    USING (inviter_id = app.current_user_id() OR app.is_community_moderator(community_id));

CREATE POLICY posts_select ON public.posts FOR SELECT TO authenticated
    USING (
        deleted_at IS NULL
        AND app.can_view_resource_scope(organization_id, visibility, author_id, department_id, community_id)
    );
CREATE POLICY posts_insert ON public.posts FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id) AND author_id = app.current_user_id());
CREATE POLICY posts_update ON public.posts FOR UPDATE TO authenticated
    USING (app.is_org_member(organization_id) AND (author_id = app.current_user_id() OR app.has_org_permission(organization_id, 'content.moderate')));
CREATE POLICY posts_delete ON public.posts FOR DELETE TO authenticated
    USING (app.is_org_member(organization_id) AND (author_id = app.current_user_id() OR app.has_org_permission(organization_id, 'content.moderate')));

CREATE POLICY community_posts_select ON public.community_posts FOR SELECT TO authenticated
    USING (app.can_access_community(organization_id, community_id));
CREATE POLICY community_posts_insert ON public.community_posts FOR INSERT TO authenticated
    WITH CHECK (app.is_community_member(community_id));
CREATE POLICY community_posts_update ON public.community_posts FOR UPDATE TO authenticated
    USING (app.is_community_moderator(community_id));
CREATE POLICY community_posts_delete ON public.community_posts FOR DELETE TO authenticated
    USING (app.is_community_moderator(community_id));

CREATE POLICY post_media_select ON public.post_media FOR SELECT TO authenticated
    USING (EXISTS (SELECT 1 FROM public.posts p WHERE p.id = post_id));
CREATE POLICY post_media_insert ON public.post_media FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id));
CREATE POLICY post_media_update ON public.post_media FOR UPDATE TO authenticated USING (false);
CREATE POLICY post_media_delete ON public.post_media FOR DELETE TO authenticated
    USING (EXISTS (SELECT 1 FROM public.posts p WHERE p.id = post_id AND p.author_id = app.current_user_id()));

CREATE POLICY comments_select ON public.comments FOR SELECT TO authenticated
    USING (deleted_at IS NULL AND EXISTS (SELECT 1 FROM public.posts p WHERE p.id = post_id));
CREATE POLICY comments_insert ON public.comments FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id) AND author_id = app.current_user_id());
CREATE POLICY comments_update ON public.comments FOR UPDATE TO authenticated
    USING (author_id = app.current_user_id() OR app.has_org_permission(organization_id, 'content.moderate'));
CREATE POLICY comments_delete ON public.comments FOR DELETE TO authenticated
    USING (author_id = app.current_user_id() OR app.has_org_permission(organization_id, 'content.moderate'));

CREATE POLICY reactions_select ON public.reactions FOR SELECT TO authenticated
    USING (app.is_org_member(organization_id));
CREATE POLICY reactions_insert ON public.reactions FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id) AND user_id = app.current_user_id());
CREATE POLICY reactions_update ON public.reactions FOR UPDATE TO authenticated
    USING (user_id = app.current_user_id());
CREATE POLICY reactions_delete ON public.reactions FOR DELETE TO authenticated
    USING (user_id = app.current_user_id());

CREATE POLICY bookmarks_select ON public.bookmarks FOR SELECT TO authenticated
    USING (app.is_org_member(organization_id) AND user_id = app.current_user_id());
CREATE POLICY bookmarks_insert ON public.bookmarks FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id) AND user_id = app.current_user_id());
CREATE POLICY bookmarks_update ON public.bookmarks FOR UPDATE TO authenticated USING (false);
CREATE POLICY bookmarks_delete ON public.bookmarks FOR DELETE TO authenticated
    USING (user_id = app.current_user_id());

CREATE POLICY hashtags_select ON public.hashtags FOR SELECT TO authenticated
    USING (app.is_org_member(organization_id));
CREATE POLICY hashtags_insert ON public.hashtags FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id));
CREATE POLICY hashtags_update ON public.hashtags FOR UPDATE TO authenticated
    USING (app.is_org_member(organization_id));
CREATE POLICY hashtags_delete ON public.hashtags FOR DELETE TO authenticated
    USING (app.has_org_permission(organization_id, 'content.moderate'));

CREATE POLICY post_hashtags_select ON public.post_hashtags FOR SELECT TO authenticated
    USING (app.is_org_member(organization_id));
CREATE POLICY post_hashtags_insert ON public.post_hashtags FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id));
CREATE POLICY post_hashtags_update ON public.post_hashtags FOR UPDATE TO authenticated USING (false);
CREATE POLICY post_hashtags_delete ON public.post_hashtags FOR DELETE TO authenticated
    USING (app.is_org_member(organization_id));

CREATE POLICY post_shares_select ON public.post_shares FOR SELECT TO authenticated
    USING (app.is_org_member(organization_id));
CREATE POLICY post_shares_insert ON public.post_shares FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id) AND user_id = app.current_user_id());
CREATE POLICY post_shares_update ON public.post_shares FOR UPDATE TO authenticated USING (false);
CREATE POLICY post_shares_delete ON public.post_shares FOR DELETE TO authenticated
    USING (user_id = app.current_user_id());

CREATE POLICY post_reports_select ON public.post_reports FOR SELECT TO authenticated
    USING (reporter_id = app.current_user_id() OR app.has_org_permission(organization_id, 'content.moderate'));
CREATE POLICY post_reports_insert ON public.post_reports FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id) AND reporter_id = app.current_user_id());
CREATE POLICY post_reports_update ON public.post_reports FOR UPDATE TO authenticated
    USING (app.has_org_permission(organization_id, 'content.moderate'));
CREATE POLICY post_reports_delete ON public.post_reports FOR DELETE TO authenticated USING (false);

-- 5. Explicit Policies: Messaging, Notifications, Events, Polls, Resources
CREATE POLICY user_blocks_select ON public.user_blocks FOR SELECT TO authenticated
    USING (blocker_id = app.current_user_id());
CREATE POLICY user_blocks_insert ON public.user_blocks FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id) AND blocker_id = app.current_user_id());
CREATE POLICY user_blocks_update ON public.user_blocks FOR UPDATE TO authenticated USING (false);
CREATE POLICY user_blocks_delete ON public.user_blocks FOR DELETE TO authenticated
    USING (blocker_id = app.current_user_id());

CREATE POLICY conversations_select ON public.conversations FOR SELECT TO authenticated
    USING (app.is_org_member(organization_id) AND app.is_conversation_member(id));
CREATE POLICY conversations_insert ON public.conversations FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id) AND created_by = app.current_user_id());
CREATE POLICY conversations_update ON public.conversations FOR UPDATE TO authenticated
    USING (app.is_org_member(organization_id) AND app.is_conversation_member(id));
CREATE POLICY conversations_delete ON public.conversations FOR DELETE TO authenticated
    USING (created_by = app.current_user_id());

CREATE POLICY conv_members_select ON public.conversation_members FOR SELECT TO authenticated
    USING (app.is_org_member(organization_id) AND app.is_conversation_member(conversation_id));
CREATE POLICY conv_members_insert ON public.conversation_members FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id));
CREATE POLICY conv_members_update ON public.conversation_members FOR UPDATE TO authenticated
    USING (user_id = app.current_user_id());
CREATE POLICY conv_members_delete ON public.conversation_members FOR DELETE TO authenticated
    USING (user_id = app.current_user_id());

CREATE POLICY messages_select ON public.messages FOR SELECT TO authenticated
    USING (deleted_at IS NULL AND app.is_org_member(organization_id) AND app.is_conversation_member(conversation_id));
CREATE POLICY messages_insert ON public.messages FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id) AND app.is_conversation_member(conversation_id) AND sender_id = app.current_user_id());
CREATE POLICY messages_update ON public.messages FOR UPDATE TO authenticated
    USING (sender_id = app.current_user_id());
CREATE POLICY messages_delete ON public.messages FOR DELETE TO authenticated
    USING (sender_id = app.current_user_id());

CREATE POLICY msg_attachments_select ON public.message_attachments FOR SELECT TO authenticated
    USING (EXISTS (SELECT 1 FROM public.messages m WHERE m.id = message_id));
CREATE POLICY msg_attachments_insert ON public.message_attachments FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id));
CREATE POLICY msg_attachments_update ON public.message_attachments FOR UPDATE TO authenticated USING (false);
CREATE POLICY msg_attachments_delete ON public.message_attachments FOR DELETE TO authenticated USING (false);

CREATE POLICY msg_receipts_select ON public.message_receipts FOR SELECT TO authenticated
    USING (EXISTS (SELECT 1 FROM public.messages m WHERE m.id = message_id));
CREATE POLICY msg_receipts_insert ON public.message_receipts FOR INSERT TO authenticated
    WITH CHECK (user_id = app.current_user_id());
CREATE POLICY msg_receipts_update ON public.message_receipts FOR UPDATE TO authenticated
    USING (user_id = app.current_user_id());
CREATE POLICY msg_receipts_delete ON public.message_receipts FOR DELETE TO authenticated USING (false);

CREATE POLICY notifications_select ON public.notifications FOR SELECT TO authenticated
    USING (recipient_id = app.current_user_id() AND app.is_org_member(organization_id));
CREATE POLICY notifications_insert ON public.notifications FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id));
CREATE POLICY notifications_update ON public.notifications FOR UPDATE TO authenticated
    USING (recipient_id = app.current_user_id());
CREATE POLICY notifications_delete ON public.notifications FOR DELETE TO authenticated
    USING (recipient_id = app.current_user_id());

CREATE POLICY notif_prefs_select ON public.notification_preferences FOR SELECT TO authenticated
    USING (user_id = app.current_user_id() AND app.is_org_member(organization_id));
CREATE POLICY notif_prefs_insert ON public.notification_preferences FOR INSERT TO authenticated
    WITH CHECK (user_id = app.current_user_id() AND app.is_org_member(organization_id));
CREATE POLICY notif_prefs_update ON public.notification_preferences FOR UPDATE TO authenticated
    USING (user_id = app.current_user_id());
CREATE POLICY notif_prefs_delete ON public.notification_preferences FOR DELETE TO authenticated
    USING (user_id = app.current_user_id());

CREATE POLICY events_select ON public.events FOR SELECT TO authenticated
    USING (app.can_view_resource_scope(organization_id, visibility, creator_id, department_id, community_id));
CREATE POLICY events_insert ON public.events FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id) AND creator_id = app.current_user_id());
CREATE POLICY events_update ON public.events FOR UPDATE TO authenticated
    USING (creator_id = app.current_user_id() OR app.has_org_permission(organization_id, 'event.manage'));
CREATE POLICY events_delete ON public.events FOR DELETE TO authenticated
    USING (creator_id = app.current_user_id() OR app.has_org_permission(organization_id, 'event.manage'));

CREATE POLICY event_regs_select ON public.event_registrations FOR SELECT TO authenticated
    USING (app.is_org_member(organization_id));
CREATE POLICY event_regs_insert ON public.event_registrations FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id) AND user_id = app.current_user_id());
CREATE POLICY event_regs_update ON public.event_registrations FOR UPDATE TO authenticated
    USING (user_id = app.current_user_id() OR app.has_org_permission(organization_id, 'event.manage'));
CREATE POLICY event_regs_delete ON public.event_registrations FOR DELETE TO authenticated
    USING (user_id = app.current_user_id());

CREATE POLICY polls_select ON public.polls FOR SELECT TO authenticated
    USING (app.is_org_member(organization_id));
CREATE POLICY polls_insert ON public.polls FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id) AND creator_id = app.current_user_id());
CREATE POLICY polls_update ON public.polls FOR UPDATE TO authenticated
    USING (creator_id = app.current_user_id() OR app.has_org_permission(organization_id, 'content.moderate'));
CREATE POLICY polls_delete ON public.polls FOR DELETE TO authenticated
    USING (creator_id = app.current_user_id() OR app.has_org_permission(organization_id, 'content.moderate'));

CREATE POLICY poll_options_select ON public.poll_options FOR SELECT TO authenticated
    USING (app.is_org_member(organization_id));
CREATE POLICY poll_options_insert ON public.poll_options FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id));
CREATE POLICY poll_options_update ON public.poll_options FOR UPDATE TO authenticated
    USING (app.is_org_member(organization_id));
CREATE POLICY poll_options_delete ON public.poll_options FOR DELETE TO authenticated USING (false);

CREATE POLICY poll_votes_select ON public.poll_votes FOR SELECT TO authenticated
    USING (app.is_org_member(organization_id));
CREATE POLICY poll_votes_insert ON public.poll_votes FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id) AND user_id = app.current_user_id());
CREATE POLICY poll_votes_update ON public.poll_votes FOR UPDATE TO authenticated USING (false);
CREATE POLICY poll_votes_delete ON public.poll_votes FOR DELETE TO authenticated
    USING (user_id = app.current_user_id());

CREATE POLICY resources_select ON public.resources FOR SELECT TO authenticated
    USING (deleted_at IS NULL AND app.can_view_resource_scope(organization_id, visibility, uploader_id, department_id, community_id));
CREATE POLICY resources_insert ON public.resources FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id) AND uploader_id = app.current_user_id());
CREATE POLICY resources_update ON public.resources FOR UPDATE TO authenticated
    USING (uploader_id = app.current_user_id() OR app.has_org_permission(organization_id, 'resource.manage'));
CREATE POLICY resources_delete ON public.resources FOR DELETE TO authenticated
    USING (uploader_id = app.current_user_id() OR app.has_org_permission(organization_id, 'resource.manage'));

CREATE POLICY file_access_logs_select ON public.file_access_logs FOR SELECT TO authenticated
    USING (user_id = app.current_user_id() OR app.has_org_permission(organization_id, 'audit.view'));
CREATE POLICY file_access_logs_insert ON public.file_access_logs FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id) AND user_id = app.current_user_id());
CREATE POLICY file_access_logs_update ON public.file_access_logs FOR UPDATE TO authenticated USING (false);
CREATE POLICY file_access_logs_delete ON public.file_access_logs FOR DELETE TO authenticated USING (false);

-- 6. Explicit Policies: AI, RAG & Moderation
CREATE POLICY knowledge_sources_select ON public.knowledge_sources FOR SELECT TO authenticated
    USING (app.can_view_resource_scope(organization_id, visibility, owner_id, department_id, community_id));
CREATE POLICY knowledge_sources_insert ON public.knowledge_sources FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id) AND owner_id = app.current_user_id());
CREATE POLICY knowledge_sources_update ON public.knowledge_sources FOR UPDATE TO authenticated
    USING (owner_id = app.current_user_id() OR app.has_org_permission(organization_id, 'ai.manage'));
CREATE POLICY knowledge_sources_delete ON public.knowledge_sources FOR DELETE TO authenticated
    USING (owner_id = app.current_user_id() OR app.has_org_permission(organization_id, 'ai.manage'));

CREATE POLICY documents_select ON public.documents FOR SELECT TO authenticated
    USING (EXISTS (SELECT 1 FROM public.knowledge_sources ks WHERE ks.id = knowledge_source_id));
CREATE POLICY documents_insert ON public.documents FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id));
CREATE POLICY documents_update ON public.documents FOR UPDATE TO authenticated
    USING (app.has_org_permission(organization_id, 'ai.manage'));
CREATE POLICY documents_delete ON public.documents FOR DELETE TO authenticated
    USING (app.has_org_permission(organization_id, 'ai.manage'));

CREATE POLICY document_chunks_select ON public.document_chunks FOR SELECT TO authenticated
    USING (
        is_active = true
        AND app.can_view_resource_scope(organization_id, visibility, owner_id, department_id, community_id)
    );
CREATE POLICY document_chunks_insert ON public.document_chunks FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id) AND owner_id = app.current_user_id());
CREATE POLICY document_chunks_update ON public.document_chunks FOR UPDATE TO authenticated
    USING (owner_id = app.current_user_id() OR app.has_org_permission(organization_id, 'ai.manage'));
CREATE POLICY document_chunks_delete ON public.document_chunks FOR DELETE TO authenticated
    USING (owner_id = app.current_user_id() OR app.has_org_permission(organization_id, 'ai.manage'));

CREATE POLICY ai_conversations_select ON public.ai_conversations FOR SELECT TO authenticated
    USING (app.is_org_member(organization_id) AND user_id = app.current_user_id());
CREATE POLICY ai_conversations_insert ON public.ai_conversations FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id) AND user_id = app.current_user_id());
CREATE POLICY ai_conversations_update ON public.ai_conversations FOR UPDATE TO authenticated
    USING (user_id = app.current_user_id());
CREATE POLICY ai_conversations_delete ON public.ai_conversations FOR DELETE TO authenticated
    USING (user_id = app.current_user_id());

CREATE POLICY ai_messages_select ON public.ai_messages FOR SELECT TO authenticated
    USING (EXISTS (SELECT 1 FROM public.ai_conversations c WHERE c.id = ai_conversation_id AND c.user_id = app.current_user_id()));
CREATE POLICY ai_messages_insert ON public.ai_messages FOR INSERT TO authenticated
    WITH CHECK (EXISTS (SELECT 1 FROM public.ai_conversations c WHERE c.id = ai_conversation_id AND c.user_id = app.current_user_id()));
CREATE POLICY ai_messages_update ON public.ai_messages FOR UPDATE TO authenticated USING (false);
CREATE POLICY ai_messages_delete ON public.ai_messages FOR DELETE TO authenticated USING (false);

CREATE POLICY ai_citations_select ON public.ai_citations FOR SELECT TO authenticated
    USING (EXISTS (SELECT 1 FROM public.ai_messages m WHERE m.id = ai_message_id));
CREATE POLICY ai_citations_insert ON public.ai_citations FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id));
CREATE POLICY ai_citations_update ON public.ai_citations FOR UPDATE TO authenticated USING (false);
CREATE POLICY ai_citations_delete ON public.ai_citations FOR DELETE TO authenticated USING (false);

CREATE POLICY moderation_results_select ON public.moderation_results FOR SELECT TO authenticated
    USING (author_id = app.current_user_id() OR app.has_org_permission(organization_id, 'content.moderate'));
CREATE POLICY moderation_results_insert ON public.moderation_results FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id));
CREATE POLICY moderation_results_update ON public.moderation_results FOR UPDATE TO authenticated
    USING (app.has_org_permission(organization_id, 'content.moderate'));
CREATE POLICY moderation_results_delete ON public.moderation_results FOR DELETE TO authenticated USING (false);

CREATE POLICY moderation_appeals_select ON public.moderation_appeals FOR SELECT TO authenticated
    USING (appellant_id = app.current_user_id() OR app.has_org_permission(organization_id, 'content.moderate'));
CREATE POLICY moderation_appeals_insert ON public.moderation_appeals FOR INSERT TO authenticated
    WITH CHECK (app.is_org_member(organization_id) AND appellant_id = app.current_user_id());
CREATE POLICY moderation_appeals_update ON public.moderation_appeals FOR UPDATE TO authenticated
    USING (app.has_org_permission(organization_id, 'content.moderate'));
CREATE POLICY moderation_appeals_delete ON public.moderation_appeals FOR DELETE TO authenticated USING (false);
