import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { MessageSquare, Plus, Send } from 'lucide-react'
import { Badge, Button, Card, EmptyState, Input } from '@/components/ui/primitives'
import { apiRequest, WS_BASE } from '@/services/api'
import { useAppStore } from '@/stores/useAppStore'
import type { ConversationItem, MessageItem } from '@/types'

interface OrgMemberSummary {
  user_id: string
  full_name: string
  email: string
}

export function MessagesPage() {
  const qc = useQueryClient()
  const { accessToken, activeOrgId, profile } = useAppStore()
  const [selectedConvId, setSelectedConvId] = useState<string | null>(null)
  const [draft, setDraft] = useState('')
  const [typingUser, setTypingUser] = useState<string | null>(null)
  const [showNewChat, setShowNewChat] = useState(false)
  const [newTitle, setNewTitle] = useState('')
  const [selectedPeer, setSelectedPeer] = useState('')
  const wsRef = useRef<WebSocket | null>(null)

  const { data: conversations } = useQuery({
    queryKey: ['conversations', activeOrgId],
    queryFn: () => apiRequest<ConversationItem[]>('/messaging/conversations'),
    enabled: Boolean(activeOrgId),
    refetchInterval: 10_000,
  })

  const { data: orgMembers } = useQuery({
    queryKey: ['org-members', activeOrgId],
    queryFn: () => apiRequest<OrgMemberSummary[]>('/organizations/current/members'),
    enabled: Boolean(activeOrgId),
  })

  const activeConvId = selectedConvId || conversations?.[0]?.id || null

  const { data: messages } = useQuery({
    queryKey: ['messages', activeConvId],
    queryFn: () => apiRequest<MessageItem[]>(`/messaging/conversations/${activeConvId}/messages`),
    enabled: Boolean(activeConvId),
    // WebSocket delivery can miss across serverless instances, so poll too.
    refetchInterval: 5_000,
  })

  useEffect(() => {
    if (!accessToken || !activeOrgId) return
    const ws = new WebSocket(`${WS_BASE}/messaging/ws?token=${encodeURIComponent(accessToken)}&organization_id=${activeOrgId}`)
    wsRef.current = ws
    ws.onmessage = (evt) => {
      try {
        const data = JSON.parse(evt.data)
        if (data.type === 'message.created') {
          qc.invalidateQueries({ queryKey: ['messages', data.message.conversation_id] })
          qc.invalidateQueries({ queryKey: ['conversations', activeOrgId] })
        } else if (data.type === 'typing' && data.conversation_id === activeConvId) {
          setTypingUser('Someone is typing...')
          setTimeout(() => setTypingUser(null), 2000)
        }
      } catch {
        // ignore invalid ws payload
      }
    }
    return () => {
      ws.close()
      wsRef.current = null
    }
  }, [accessToken, activeOrgId, activeConvId, qc])

  const sendMessage = useMutation({
    mutationFn: () =>
      apiRequest<MessageItem>(`/messaging/conversations/${activeConvId}/messages`, {
        method: 'POST',
        body: JSON.stringify({ content: draft, message_type: 'text' }),
      }),
    onSuccess: () => {
      setDraft('')
      qc.invalidateQueries({ queryKey: ['messages', activeConvId] })
      qc.invalidateQueries({ queryKey: ['conversations', activeOrgId] })
    },
  })

  const createConversation = useMutation({
    mutationFn: () =>
      apiRequest<ConversationItem>('/messaging/conversations', {
        method: 'POST',
        body: JSON.stringify({
          conversation_type: newTitle.trim() ? 'group' : 'direct',
          title: newTitle.trim(),
          member_user_ids: selectedPeer ? [selectedPeer] : [],
        }),
      }),
    onSuccess: (conv) => {
      setShowNewChat(false)
      setNewTitle('')
      setSelectedConvId(conv.id)
      qc.invalidateQueries({ queryKey: ['conversations', activeOrgId] })
    },
  })

  return (
    <div className="grid md:grid-cols-3 gap-4 h-[calc(100vh-8rem)]">
      <Card className="p-3 flex flex-col gap-3 overflow-hidden">
        <div className="flex items-center justify-between">
          <h2 className="font-semibold text-sm">Conversations</h2>
          <Button size="sm" variant="outline" onClick={() => setShowNewChat((v) => !v)}>
            <Plus className="h-3.5 w-3.5" /> New
          </Button>
        </div>

        {showNewChat && (
          <div className="p-2.5 rounded-lg border bg-muted/30 space-y-2">
            <Input placeholder="Optional group title" value={newTitle} onChange={(e) => setNewTitle(e.target.value)} />
            <select
              value={selectedPeer}
              onChange={(e) => setSelectedPeer(e.target.value)}
              className="w-full h-8 rounded-md border bg-background px-2 text-xs"
            >
              <option value="">Select teammate...</option>
              {orgMembers
                ?.filter((m) => m.user_id !== profile?.id)
                .map((m) => (
                  <option key={m.user_id} value={m.user_id}>
                    {m.full_name} ({m.email})
                  </option>
                ))}
            </select>
            <Button size="sm" className="w-full" disabled={!selectedPeer} onClick={() => createConversation.mutate()}>
              Start Chat
            </Button>
          </div>
        )}

        <div className="flex-1 overflow-y-auto space-y-1">
          {conversations?.map((c) => (
            <button
              key={c.id}
              onClick={() => setSelectedConvId(c.id)}
              className={`w-full text-left rounded-lg px-3 py-2 text-sm flex items-center justify-between ${
                activeConvId === c.id ? 'bg-primary/10 text-primary font-medium' : 'hover:bg-accent'
              }`}
            >
              <span className="truncate">{c.title || `${c.conversation_type} chat`}</span>
              {c.unread_count > 0 && <Badge>{c.unread_count}</Badge>}
            </button>
          ))}
        </div>
      </Card>

      <Card className="md:col-span-2 flex flex-col overflow-hidden">
        {!activeConvId ? (
          <div className="m-auto p-6">
            <EmptyState
              icon={<MessageSquare className="h-6 w-6" />}
              title="No conversation selected"
              description="Start a direct chat, group thread, or open a community channel."
            />
          </div>
        ) : (
          <>
            <div className="flex-1 overflow-y-auto p-4 space-y-3">
              {messages?.map((m) => {
                const mine = m.sender_id === profile?.id
                return (
                  <div key={m.id} className={`flex flex-col ${mine ? 'items-end' : 'items-start'}`}>
                    <span className="text-[11px] text-muted-foreground mb-0.5">{m.sender_name}</span>
                    <div
                      className={`rounded-xl px-3.5 py-2 text-sm max-w-[75%] ${
                        mine ? 'bg-primary text-primary-foreground' : 'bg-muted'
                      }`}
                    >
                      {m.content}
                    </div>
                  </div>
                )
              })}
              {typingUser && <div className="text-xs italic text-muted-foreground">{typingUser}</div>}
            </div>

            <form
              onSubmit={(e) => {
                e.preventDefault()
                if (draft.trim()) sendMessage.mutate()
              }}
              className="p-3 border-t flex gap-2"
            >
              <Input
                value={draft}
                onChange={(e) => {
                  setDraft(e.target.value)
                  if (wsRef.current?.readyState === WebSocket.OPEN) {
                    wsRef.current.send(JSON.stringify({ type: 'typing', conversation_id: activeConvId }))
                  }
                }}
                placeholder="Type an encrypted-in-transit organizational message..."
              />
              <Button type="submit" disabled={!draft.trim() || sendMessage.isPending}>
                <Send className="h-4 w-4" />
              </Button>
            </form>
          </>
        )}
      </Card>
    </div>
  )
}
