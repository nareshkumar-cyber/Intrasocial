-- ============================================================================
-- Seed Data: System Roles and Granular RBAC Permissions Catalog
-- (Contains NO hardcoded user accounts or insecure default credentials)
-- ============================================================================

INSERT INTO public.roles (id, organization_id, name, slug, description, is_system, priority)
VALUES
    ('10000000-0000-0000-0000-000000000001', NULL, 'Platform Super Admin', 'platform_super_admin', 'Platform-level operator (cannot read private org content without explicit support grant)', true, 1),
    ('10000000-0000-0000-0000-000000000002', NULL, 'Organization Admin', 'org_admin', 'Full administrative control inside an organization', true, 10),
    ('10000000-0000-0000-0000-000000000003', NULL, 'Department Admin', 'dept_admin', 'Manages department members, posts, and events', true, 20),
    ('10000000-0000-0000-0000-000000000004', NULL, 'Moderator', 'moderator', 'Reviews reported content and AI moderation queues', true, 30),
    ('10000000-0000-0000-0000-000000000005', NULL, 'Faculty / Manager', 'faculty_manager', 'Creates official announcements, events, and resources', true, 40),
    ('10000000-0000-0000-0000-000000000006', NULL, 'Normal Member', 'member', 'Standard organization member (employee/student)', true, 50),
    ('10000000-0000-0000-0000-000000000007', NULL, 'Guest', 'guest', 'Restricted read/participate access where allowed', true, 90)
ON CONFLICT DO NOTHING;

INSERT INTO public.permissions (id, key, category, description)
VALUES
    ('20000000-0000-0000-0000-000000000001', 'org.manage', 'organization', 'Update organization settings, branding, domains, and support grants'),
    ('20000000-0000-0000-0000-000000000002', 'dept.manage', 'organization', 'Create, edit, and delete departments'),
    ('20000000-0000-0000-0000-000000000003', 'role.manage', 'rbac', 'Create and edit custom roles and permissions'),
    ('20000000-0000-0000-0000-000000000004', 'member.manage', 'organization', 'Invite, approve, suspend, or update member roles'),
    ('20000000-0000-0000-0000-000000000005', 'community.manage_all', 'communities', 'Manage any community in the organization'),
    ('20000000-0000-0000-0000-000000000006', 'content.moderate', 'moderation', 'Moderate posts, comments, reports, and appeals'),
    ('20000000-0000-0000-0000-000000000007', 'content.pin', 'social', 'Pin organization or department posts'),
    ('20000000-0000-0000-0000-000000000008', 'content.announce', 'social', 'Publish official announcement posts'),
    ('20000000-0000-0000-0000-000000000009', 'event.manage', 'events', 'Manage organization events and attendance'),
    ('20000000-0000-0000-0000-000000000010', 'resource.manage', 'resources', 'Manage and delete shared organization resources'),
    ('20000000-0000-0000-0000-000000000011', 'ai.manage', 'ai', 'Configure AI settings and manage knowledge sources'),
    ('20000000-0000-0000-0000-000000000012', 'audit.view', 'security', 'View organization security audit and file access logs'),
    ('20000000-0000-0000-0000-000000000013', 'analytics.view', 'admin', 'View organization usage and analytics dashboards'),
    ('20000000-0000-0000-0000-000000000014', 'social.post', 'social', 'Create posts, comments, and polls'),
    ('20000000-0000-0000-0000-000000000015', 'messaging.use', 'messaging', 'Send direct and group messages'),
    ('20000000-0000-0000-0000-000000000016', 'ai.query', 'ai', 'Query the organization AI RAG assistant')
ON CONFLICT (key) DO NOTHING;

-- Map Organization Admin -> all org permissions
INSERT INTO public.role_permissions (role_id, permission_id)
SELECT '10000000-0000-0000-0000-000000000002', id FROM public.permissions
ON CONFLICT DO NOTHING;

-- Map Department Admin
INSERT INTO public.role_permissions (role_id, permission_id)
SELECT '10000000-0000-0000-0000-000000000003', id FROM public.permissions
WHERE key IN ('dept.manage','member.manage','content.moderate','content.pin','content.announce','event.manage','resource.manage','analytics.view','social.post','messaging.use','ai.query')
ON CONFLICT DO NOTHING;

-- Map Moderator
INSERT INTO public.role_permissions (role_id, permission_id)
SELECT '10000000-0000-0000-0000-000000000004', id FROM public.permissions
WHERE key IN ('content.moderate','content.pin','social.post','messaging.use','ai.query')
ON CONFLICT DO NOTHING;

-- Map Faculty / Manager
INSERT INTO public.role_permissions (role_id, permission_id)
SELECT '10000000-0000-0000-0000-000000000005', id FROM public.permissions
WHERE key IN ('content.pin','content.announce','event.manage','resource.manage','social.post','messaging.use','ai.query')
ON CONFLICT DO NOTHING;

-- Map Normal Member
INSERT INTO public.role_permissions (role_id, permission_id)
SELECT '10000000-0000-0000-0000-000000000006', id FROM public.permissions
WHERE key IN ('social.post','messaging.use','ai.query')
ON CONFLICT DO NOTHING;

-- Map Guest
INSERT INTO public.role_permissions (role_id, permission_id)
SELECT '10000000-0000-0000-0000-000000000007', id FROM public.permissions
WHERE key IN ('social.post')
ON CONFLICT DO NOTHING;
