import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Bell, CheckCheck } from 'lucide-react'
import { Badge, Button, Card, CardContent, EmptyState } from '@/components/ui/primitives'
import { apiRequest } from '@/services/api'
import { useAppStore } from '@/stores/useAppStore'
import type { NotificationItem } from '@/types'

export function NotificationsPage() {
  const qc = useQueryClient()
  const { activeOrgId } = useAppStore()

  const { data: notifications, isLoading } = useQuery({
    queryKey: ['notifications', activeOrgId],
    queryFn: () => apiRequest<NotificationItem[]>('/notifications'),
    enabled: Boolean(activeOrgId),
  })

  const markRead = useMutation({
    mutationFn: (id: string) => apiRequest(`/notifications/${id}/read`, { method: 'POST' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['notifications', activeOrgId] }),
  })

  const markAllRead = useMutation({
    mutationFn: () => apiRequest('/notifications/read-all', { method: 'POST' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['notifications', activeOrgId] }),
  })

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Notifications</h1>
          <p className="text-sm text-muted-foreground">Real-time mentions, reactions, messages, and organizational alerts.</p>
        </div>
        <Button variant="outline" size="sm" onClick={() => markAllRead.mutate()}>
          <CheckCheck className="h-4 w-4" /> Mark All Read
        </Button>
      </div>

      {isLoading && <Card className="p-6 text-sm text-muted-foreground">Loading notifications...</Card>}

      {!isLoading && notifications?.length === 0 && (
        <EmptyState icon={<Bell className="h-6 w-6" />} title="All caught up" description="No unread notifications in this organization." />
      )}

      <div className="space-y-2.5">
        {notifications?.map((n) => (
          <Card key={n.id} className={n.is_read ? 'opacity-70' : 'border-primary/40'}>
            <CardContent className="py-4 flex items-center justify-between gap-4">
              <div className="space-y-1">
                <div className="flex items-center gap-2">
                  <Badge variant="outline">{n.notification_type}</Badge>
                  <span className="font-medium text-sm">{n.title}</span>
                </div>
                {n.body && <p className="text-xs text-muted-foreground">{n.body}</p>}
                <p className="text-[11px] text-muted-foreground">{new Date(n.created_at).toLocaleString()}</p>
              </div>
              {!n.is_read && (
                <Button size="sm" variant="ghost" onClick={() => markRead.mutate(n.id)}>
                  Mark read
                </Button>
              )}
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  )
}
