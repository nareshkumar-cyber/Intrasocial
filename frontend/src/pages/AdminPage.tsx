import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ShieldAlert } from 'lucide-react'
import { Badge, Button, Card, CardContent, CardHeader, CardTitle, Input } from '@/components/ui/primitives'
import { apiRequest } from '@/services/api'
import { useAppStore } from '@/stores/useAppStore'

interface OrgAnalytics {
  total_users: number
  new_registrations_7d: number
  total_posts: number
  total_comments: number
  total_communities: number
  total_messages: number
  total_events: number
  total_ai_threads: number
  flagged_moderation_count: number
  open_reports_count: number
  storage_used_bytes: number
  storage_limit_bytes: number
}

interface ModerationItem {
  id: string
  target_type: string
  target_id: string
  confidence_score: number
  rationale: string
  status: string
  created_at: string
}

interface AuditEntry {
  id: string
  action: string
  target_type: string
  outcome: string
  created_at: string
}

export function AdminPage() {
  const qc = useQueryClient()
  const { activeOrgId } = useAppStore()
  const [deptName, setDeptName] = useState('')
  const [deptSlug, setDeptSlug] = useState('')

  const { data: analytics } = useQuery({
    queryKey: ['admin-analytics', activeOrgId],
    queryFn: () => apiRequest<OrgAnalytics>('/admin/org/analytics'),
    enabled: Boolean(activeOrgId),
  })

  const { data: modQueue } = useQuery({
    queryKey: ['admin-moderation', activeOrgId],
    queryFn: () => apiRequest<ModerationItem[]>('/ai/moderation/queue'),
    enabled: Boolean(activeOrgId),
  })

  const { data: auditLogs } = useQuery({
    queryKey: ['admin-audit', activeOrgId],
    queryFn: () => apiRequest<AuditEntry[]>('/admin/org/audit-logs'),
    enabled: Boolean(activeOrgId),
  })

  const reviewMod = useMutation({
    mutationFn: ({ id, status }: { id: string; status: 'confirmed_violation' | 'dismissed' }) =>
      apiRequest(`/ai/moderation/${id}`, { method: 'PATCH', body: JSON.stringify({ status }) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['admin-moderation', activeOrgId] }),
  })

  const createDept = useMutation({
    mutationFn: () =>
      apiRequest('/organizations/current/departments', {
        method: 'POST',
        body: JSON.stringify({ name: deptName, slug: deptSlug }),
      }),
    onSuccess: () => {
      setDeptName('')
      setDeptSlug('')
    },
  })

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
          <ShieldAlert className="h-6 w-6 text-primary" /> Organization Admin &amp; Security Dashboard
        </h1>
        <p className="text-sm text-muted-foreground">Monitor analytics, moderate flagged items, manage departments, and inspect audit logs.</p>
      </div>

      {analytics && (
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
          {[
            ['Active Users', analytics.total_users],
            ['Posts', analytics.total_posts],
            ['Communities', analytics.total_communities],
            ['Messages', analytics.total_messages],
            ['AI Threads', analytics.total_ai_threads],
          ].map(([label, val]) => (
            <Card key={String(label)}>
              <CardContent className="pt-4">
                <div className="text-xs text-muted-foreground">{label}</div>
                <div className="text-2xl font-bold mt-1">{val}</div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      <div className="grid lg:grid-cols-2 gap-6">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">AI Moderation Queue</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {modQueue?.length === 0 && <p className="text-xs text-muted-foreground">No pending moderation items.</p>}
            {modQueue?.map((item) => (
              <div key={item.id} className="border rounded-lg p-3 space-y-2 text-sm">
                <div className="flex items-center justify-between">
                  <Badge variant="destructive">{item.target_type}</Badge>
                  <span className="text-xs text-muted-foreground">score: {item.confidence_score}</span>
                </div>
                <p className="text-xs text-muted-foreground">{item.rationale}</p>
                <div className="flex gap-2">
                  <Button size="sm" variant="destructive" onClick={() => reviewMod.mutate({ id: item.id, status: 'confirmed_violation' })}>
                    Confirm Removal
                  </Button>
                  <Button size="sm" variant="outline" onClick={() => reviewMod.mutate({ id: item.id, status: 'dismissed' })}>
                    Dismiss
                  </Button>
                </div>
              </div>
            ))}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">Department Management</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="grid sm:grid-cols-2 gap-2">
              <Input placeholder="Department Name" value={deptName} onChange={(e) => setDeptName(e.target.value)} />
              <Input placeholder="slug (e.g. cs-dept)" value={deptSlug} onChange={(e) => setDeptSlug(e.target.value)} />
            </div>
            <Button size="sm" disabled={!deptName.trim() || !deptSlug.trim()} onClick={() => createDept.mutate()}>
              Create Department
            </Button>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Security Audit Logs</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 max-h-80 overflow-y-auto text-xs">
          {auditLogs?.map((log) => (
            <div key={log.id} className="flex items-center justify-between border-b pb-1.5 last:border-b-0">
              <div>
                <span className="font-mono font-medium">{log.action}</span>{' '}
                <span className="text-muted-foreground">({log.target_type || 'system'})</span>
              </div>
              <div className="flex items-center gap-2">
                <Badge variant={log.outcome === 'success' ? 'secondary' : 'destructive'}>{log.outcome}</Badge>
                <span className="text-muted-foreground">{new Date(log.created_at).toLocaleString()}</span>
              </div>
            </div>
          ))}
        </CardContent>
      </Card>
    </div>
  )
}
