import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Lock, Plus, Users } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Badge, Button, Card, CardContent, CardHeader, CardTitle, EmptyState, Input, Textarea } from '@/components/ui/primitives'
import { apiRequest } from '@/services/api'
import { useAppStore } from '@/stores/useAppStore'
import type { CommunityItem } from '@/types'

export function CommunitiesPage() {
  const qc = useQueryClient()
  const { activeOrgId } = useAppStore()
  const [showCreate, setShowCreate] = useState(false)
  const [name, setName] = useState('')
  const [slug, setSlug] = useState('')
  const [description, setDescription] = useState('')
  const [visibility, setVisibility] = useState<'public' | 'private'>('public')
  const [joinPolicy, setJoinPolicy] = useState<'open' | 'approval_required' | 'invite_only'>('open')

  const { data: communities, isLoading } = useQuery({
    queryKey: ['communities', activeOrgId],
    queryFn: () => apiRequest<CommunityItem[]>('/communities'),
    enabled: Boolean(activeOrgId),
  })

  const createCommunity = useMutation({
    mutationFn: () =>
      apiRequest<CommunityItem>('/communities', {
        method: 'POST',
        body: JSON.stringify({ name, slug, description, visibility, join_policy: joinPolicy }),
      }),
    onSuccess: () => {
      setShowCreate(false)
      setName('')
      setSlug('')
      setDescription('')
      qc.invalidateQueries({ queryKey: ['communities', activeOrgId] })
    },
  })

  const joinCommunity = useMutation({
    mutationFn: (id: string) => apiRequest(`/communities/${id}/join`, { method: 'POST' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['communities', activeOrgId] }),
  })

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Communities</h1>
          <p className="text-sm text-muted-foreground">Join department groups, coding clubs, research teams, and project spaces.</p>
        </div>
        <Button onClick={() => setShowCreate((v) => !v)}>
          <Plus className="h-4 w-4" /> New Community
        </Button>
      </div>

      {showCreate && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Create Organization Community</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="grid sm:grid-cols-2 gap-3">
              <Input placeholder="Community Name (e.g. AI & ML)" value={name} onChange={(e) => setName(e.target.value)} />
              <Input placeholder="slug (e.g. ai-ml)" value={slug} onChange={(e) => setSlug(e.target.value)} />
            </div>
            <Textarea placeholder="Purpose and guidelines..." value={description} onChange={(e) => setDescription(e.target.value)} />
            <div className="flex flex-wrap gap-3">
              <select
                value={visibility}
                onChange={(e) => setVisibility(e.target.value as 'public' | 'private')}
                className="h-9 rounded-md border bg-background px-3 text-sm"
              >
                <option value="public">Public (org-wide)</option>
                <option value="private">Private</option>
              </select>
              <select
                value={joinPolicy}
                onChange={(e) => setJoinPolicy(e.target.value as 'open' | 'approval_required' | 'invite_only')}
                className="h-9 rounded-md border bg-background px-3 text-sm"
              >
                <option value="open">Open Join</option>
                <option value="approval_required">Approval Required</option>
                <option value="invite_only">Invite Only</option>
              </select>
              <Button disabled={!name.trim() || !slug.trim() || createCommunity.isPending} onClick={() => createCommunity.mutate()}>
                Create Community
              </Button>
            </div>
          </CardContent>
        </Card>
      )}

      {isLoading && <Card className="p-8 text-center text-sm text-muted-foreground">Loading communities...</Card>}

      {!isLoading && communities && communities.length === 0 && (
        <EmptyState
          icon={<Users className="h-6 w-6" />}
          title="No communities yet"
          description="Create your first organization community for departments, clubs, or project groups."
        />
      )}

      <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-4">
        {communities?.map((c) => (
          <Card key={c.id} className="flex flex-col justify-between">
            <CardHeader>
              <div className="flex items-center justify-between gap-2">
                <CardTitle className="text-base truncate">
                  <Link to={`/app/communities/${c.id}`} className="hover:underline">
                    {c.name}
                  </Link>
                </CardTitle>
                {c.visibility === 'private' && <Lock className="h-4 w-4 text-muted-foreground shrink-0" />}
              </div>
              <div className="flex gap-1.5 pt-1">
                <Badge variant="outline">{c.member_count} members</Badge>
                <Badge variant="secondary">{c.join_policy.replace('_', ' ')}</Badge>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              <p className="text-sm text-muted-foreground line-clamp-3">{c.description || 'No description provided.'}</p>
              <div className="flex items-center justify-between">
                <Link to={`/app/communities/${c.id}`}>
                  <Button size="sm" variant="outline">Open</Button>
                </Link>
                {!c.my_membership_status ? (
                  <Button size="sm" onClick={() => joinCommunity.mutate(c.id)}>
                    {c.join_policy === 'approval_required' ? 'Request Join' : 'Join'}
                  </Button>
                ) : (
                  <Badge>{c.my_membership_status}</Badge>
                )}
              </div>
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  )
}
