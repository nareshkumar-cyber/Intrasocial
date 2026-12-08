import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Settings } from 'lucide-react'
import { Button, Card, CardContent, CardHeader, CardTitle, Input } from '@/components/ui/primitives'
import { apiRequest } from '@/services/api'
import { useAppStore } from '@/stores/useAppStore'

interface OrgSettings {
  allow_domain_auto_join: boolean
  require_admin_approval: boolean
  allow_guest_access: boolean
  max_upload_mb: number
  ai_rag_enabled: boolean
  ai_moderation_enabled: boolean
  lan_only_mode: boolean
}

interface NotifPrefs {
  in_app_enabled: boolean
  browser_push_enabled: boolean
  email_digest_enabled: boolean
}

export function SettingsPage() {
  const qc = useQueryClient()
  const { activeOrgId, memberships, theme, toggleTheme } = useAppStore()
  const activeMembership = memberships.find((m) => m.organization_id === activeOrgId)
  const canManageOrg = activeMembership?.permissions.includes('org.manage')
  const [inviteEmail, setInviteEmail] = useState('')
  const [inviteTokenResult, setInviteTokenResult] = useState<string | null>(null)

  const { data: notifPrefs } = useQuery({
    queryKey: ['notif-prefs', activeOrgId],
    queryFn: () => apiRequest<NotifPrefs>('/notifications/preferences'),
    enabled: Boolean(activeOrgId),
  })

  const { data: orgSettings } = useQuery({
    queryKey: ['org-settings', activeOrgId],
    queryFn: () => apiRequest<OrgSettings>('/organizations/current/settings'),
    enabled: Boolean(activeOrgId),
  })

  const updateNotif = useMutation({
    mutationFn: (patch: Partial<NotifPrefs>) =>
      apiRequest('/notifications/preferences', { method: 'PATCH', body: JSON.stringify(patch) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['notif-prefs', activeOrgId] }),
  })

  const updateOrgSettings = useMutation({
    mutationFn: (patch: Partial<OrgSettings>) =>
      apiRequest('/organizations/current/settings', { method: 'PATCH', body: JSON.stringify(patch) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['org-settings', activeOrgId] }),
  })

  const sendInvite = useMutation({
    mutationFn: () =>
      apiRequest<{ invite_token: string }>('/organizations/current/invitations', {
        method: 'POST',
        body: JSON.stringify({ email: inviteEmail, role_slug: 'member' }),
      }),
    onSuccess: (res) => {
      setInviteTokenResult(res.invite_token)
      setInviteEmail('')
    },
  })

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2"><Settings className="h-6 w-6" /> Settings</h1>
        <p className="text-sm text-muted-foreground">Personal preferences and organization workspace policies.</p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Appearance &amp; Notifications</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3 text-sm">
          <div className="flex items-center justify-between">
            <span>Theme Mode ({theme})</span>
            <Button size="sm" variant="outline" onClick={toggleTheme}>Switch Theme</Button>
          </div>
          {notifPrefs && (
            <>
              <label className="flex items-center justify-between">
                <span>In-app notifications</span>
                <input
                  type="checkbox"
                  checked={notifPrefs.in_app_enabled}
                  onChange={(e) => updateNotif.mutate({ in_app_enabled: e.target.checked })}
                />
              </label>
              <label className="flex items-center justify-between">
                <span>Email digest</span>
                <input
                  type="checkbox"
                  checked={notifPrefs.email_digest_enabled}
                  onChange={(e) => updateNotif.mutate({ email_digest_enabled: e.target.checked })}
                />
              </label>
            </>
          )}
        </CardContent>
      </Card>

      {canManageOrg && orgSettings && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Organization Policies &amp; Invitations</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4 text-sm">
            <label className="flex items-center justify-between">
              <span>Enable AI RAG Knowledge Assistant</span>
              <input
                type="checkbox"
                checked={orgSettings.ai_rag_enabled}
                onChange={(e) => updateOrgSettings.mutate({ ai_rag_enabled: e.target.checked })}
              />
            </label>
            <label className="flex items-center justify-between">
              <span>Enable AI Content Moderation</span>
              <input
                type="checkbox"
                checked={orgSettings.ai_moderation_enabled}
                onChange={(e) => updateOrgSettings.mutate({ ai_moderation_enabled: e.target.checked })}
              />
            </label>
            <label className="flex items-center justify-between">
              <span>LAN-Only Access Mode</span>
              <input
                type="checkbox"
                checked={orgSettings.lan_only_mode}
                onChange={(e) => updateOrgSettings.mutate({ lan_only_mode: e.target.checked })}
              />
            </label>

            <div className="pt-3 border-t space-y-2">
              <div className="font-medium">Invite Member to Organization</div>
              <div className="flex gap-2">
                <Input
                  type="email"
                  placeholder="colleague@organization.edu"
                  value={inviteEmail}
                  onChange={(e) => setInviteEmail(e.target.value)}
                />
                <Button disabled={!inviteEmail.trim()} onClick={() => sendInvite.mutate()}>
                  Generate Invite
                </Button>
              </div>
              {inviteTokenResult && (
                <div className="p-2.5 rounded bg-muted text-xs break-all">
                  Invite token (share securely once): <code>{inviteTokenResult}</code>
                </div>
              )}
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  )
}
