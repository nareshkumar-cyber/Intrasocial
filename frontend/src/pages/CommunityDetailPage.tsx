import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useParams } from 'react-router-dom'
import { Badge, Button, Card, CardContent, CardHeader, CardTitle, Textarea } from '@/components/ui/primitives'
import { apiRequest } from '@/services/api'
import type { CommunityItem, PostItem } from '@/types'

interface CommunityMemberItem {
  id: string
  user_id: string
  full_name: string
  designation: string
  role: string
  status: string
}

export function CommunityDetailPage() {
  const { communityId } = useParams<{ communityId: string }>()
  const qc = useQueryClient()
  const [content, setContent] = useState('')

  const { data: community } = useQuery({
    queryKey: ['community', communityId],
    queryFn: () => apiRequest<CommunityItem>(`/communities/${communityId}`),
    enabled: Boolean(communityId),
  })

  const { data: posts } = useQuery({
    queryKey: ['community-feed', communityId],
    queryFn: () => apiRequest<PostItem[]>(`/social/feed?feed_type=community&community_id=${communityId}`),
    enabled: Boolean(communityId),
  })

  const { data: members } = useQuery({
    queryKey: ['community-members', communityId],
    queryFn: () => apiRequest<CommunityMemberItem[]>(`/communities/${communityId}/members`),
    enabled: Boolean(communityId),
  })

  const postToCommunity = useMutation({
    mutationFn: () =>
      apiRequest('/social/posts', {
        method: 'POST',
        body: JSON.stringify({
          content,
          visibility: 'community',
          community_id: communityId,
          post_type: 'text',
        }),
      }),
    onSuccess: () => {
      setContent('')
      qc.invalidateQueries({ queryKey: ['community-feed', communityId] })
    },
  })

  const approveMember = useMutation({
    mutationFn: (userId: string) =>
      apiRequest(`/communities/${communityId}/members/${userId}`, {
        method: 'PATCH',
        body: JSON.stringify({ status: 'active' }),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['community-members', communityId] })
      qc.invalidateQueries({ queryKey: ['community', communityId] })
    },
  })

  if (!community) return <Card className="p-8 text-center text-sm text-muted-foreground">Loading community...</Card>

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <CardTitle className="text-2xl">{community.name}</CardTitle>
              <p className="text-sm text-muted-foreground mt-1">{community.description}</p>
            </div>
            <div className="flex gap-2">
              <Badge>{community.member_count} members</Badge>
              <Badge variant="outline">{community.visibility}</Badge>
            </div>
          </div>
        </CardHeader>
      </Card>

      <div className="grid lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 space-y-4">
          {community.my_membership_status === 'active' && (
            <Card>
              <CardContent className="pt-5 space-y-3">
                <Textarea
                  placeholder={`Post to ${community.name}...`}
                  value={content}
                  onChange={(e) => setContent(e.target.value)}
                />
                <div className="flex justify-end">
                  <Button size="sm" disabled={!content.trim()} onClick={() => postToCommunity.mutate()}>
                    Post in Community
                  </Button>
                </div>
              </CardContent>
            </Card>
          )}
          {posts?.map((p) => (
            <Card key={p.id}>
              <CardContent className="pt-5 space-y-2">
                <div className="text-sm font-semibold">{p.author.full_name}</div>
                <p className="text-sm whitespace-pre-wrap">{p.content}</p>
              </CardContent>
            </Card>
          ))}
        </div>

        <Card className="h-fit">
          <CardHeader>
            <CardTitle className="text-base">Members</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2.5">
            {members?.map((m) => (
              <div key={m.id} className="flex items-center justify-between text-sm">
                <div>
                  <div className="font-medium">{m.full_name}</div>
                  <div className="text-xs text-muted-foreground">{m.role} · {m.status}</div>
                </div>
                {m.status === 'pending' && ['admin', 'moderator'].includes(community.my_role || '') && (
                  <Button size="sm" onClick={() => approveMember.mutate(m.user_id)}>Approve</Button>
                )}
              </div>
            ))}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
