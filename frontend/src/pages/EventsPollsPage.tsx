import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { BarChart3, Calendar, MapPin, Plus, Video } from 'lucide-react'
import { Badge, Button, Card, CardContent, CardHeader, CardTitle, EmptyState, Input, Textarea } from '@/components/ui/primitives'
import { apiRequest } from '@/services/api'
import { useAppStore } from '@/stores/useAppStore'
import type { EventItem, PollItem } from '@/types'

export function EventsPollsPage() {
  const qc = useQueryClient()
  const { activeOrgId } = useAppStore()
  const [tab, setTab] = useState<'events' | 'polls'>('events')

  // Event form
  const [evTitle, setEvTitle] = useState('')
  const [evDesc, setEvDesc] = useState('')
  const [evLocation, setEvLocation] = useState('')
  const [evMeetingUrl, setEvMeetingUrl] = useState('')
  const [evStart, setEvStart] = useState('')
  const [evEnd, setEvEnd] = useState('')

  // Poll form
  const [pollQ, setPollQ] = useState('')
  const [pollOpts, setPollOpts] = useState('Option A, Option B')
  const [multiChoice, setMultiChoice] = useState(false)

  const { data: events } = useQuery({
    queryKey: ['events', activeOrgId],
    queryFn: () => apiRequest<EventItem[]>('/events'),
    enabled: Boolean(activeOrgId),
  })

  const { data: polls } = useQuery({
    queryKey: ['polls', activeOrgId],
    queryFn: () => apiRequest<PollItem[]>('/polls'),
    enabled: Boolean(activeOrgId),
  })

  const createEvent = useMutation({
    mutationFn: () =>
      apiRequest('/events', {
        method: 'POST',
        body: JSON.stringify({
          title: evTitle,
          description: evDesc,
          location: evLocation,
          meeting_url: evMeetingUrl,
          start_time: new Date(evStart).toISOString(),
          end_time: new Date(evEnd).toISOString(),
          visibility: 'organization',
        }),
      }),
    onSuccess: () => {
      setEvTitle('')
      setEvDesc('')
      setEvLocation('')
      setEvMeetingUrl('')
      qc.invalidateQueries({ queryKey: ['events', activeOrgId] })
    },
  })

  const registerEvent = useMutation({
    mutationFn: (id: string) => apiRequest(`/events/${id}/register`, { method: 'POST' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['events', activeOrgId] }),
  })

  const createPoll = useMutation({
    mutationFn: () =>
      apiRequest('/polls', {
        method: 'POST',
        body: JSON.stringify({
          question: pollQ,
          options: pollOpts.split(',').map((s) => s.trim()).filter(Boolean),
          allow_multiple_choices: multiChoice,
        }),
      }),
    onSuccess: () => {
      setPollQ('')
      qc.invalidateQueries({ queryKey: ['polls', activeOrgId] })
    },
  })

  const votePoll = useMutation({
    mutationFn: ({ pollId, optionId }: { pollId: string; optionId: string }) =>
      apiRequest(`/polls/${pollId}/vote`, {
        method: 'POST',
        body: JSON.stringify({ option_ids: [optionId] }),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['polls', activeOrgId] }),
  })

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Events &amp; Polls</h1>
          <p className="text-sm text-muted-foreground">Organize workshops, townhalls, and real-time organizational polls.</p>
        </div>
        <div className="flex gap-2">
          <Button variant={tab === 'events' ? 'default' : 'outline'} onClick={() => setTab('events')}>
            <Calendar className="h-4 w-4" /> Events
          </Button>
          <Button variant={tab === 'polls' ? 'default' : 'outline'} onClick={() => setTab('polls')}>
            <BarChart3 className="h-4 w-4" /> Polls
          </Button>
        </div>
      </div>

      {tab === 'events' ? (
        <div className="space-y-6">
          <Card>
            <CardHeader>
              <CardTitle className="text-base flex items-center gap-2"><Plus className="h-4 w-4" /> Schedule Event</CardTitle>
            </CardHeader>
            <CardContent className="grid sm:grid-cols-2 gap-3">
              <Input placeholder="Event Title" value={evTitle} onChange={(e) => setEvTitle(e.target.value)} />
              <Input placeholder="Location (e.g. Auditorium B)" value={evLocation} onChange={(e) => setEvLocation(e.target.value)} />
              <Input type="datetime-local" value={evStart} onChange={(e) => setEvStart(e.target.value)} />
              <Input type="datetime-local" value={evEnd} onChange={(e) => setEvEnd(e.target.value)} />
              <Input placeholder="Meeting URL (optional)" value={evMeetingUrl} onChange={(e) => setEvMeetingUrl(e.target.value)} className="sm:col-span-2" />
              <Textarea placeholder="Description & agenda" value={evDesc} onChange={(e) => setEvDesc(e.target.value)} className="sm:col-span-2" />
              <div className="sm:col-span-2 flex justify-end">
                <Button disabled={!evTitle || !evStart || !evEnd} onClick={() => createEvent.mutate()}>
                  Create Event
                </Button>
              </div>
            </CardContent>
          </Card>

          {events?.length === 0 ? (
            <EmptyState icon={<Calendar className="h-6 w-6" />} title="No upcoming events" description="Schedule an organizational workshop, seminar, or team meeting above." />
          ) : (
            <div className="grid md:grid-cols-2 gap-4">
              {events?.map((ev) => (
                <Card key={ev.id}>
                  <CardHeader>
                    <div className="flex items-start justify-between gap-2">
                      <CardTitle className="text-base">{ev.title}</CardTitle>
                      <Badge variant="outline">{ev.status}</Badge>
                    </div>
                    <p className="text-xs text-muted-foreground">
                      {new Date(ev.start_time).toLocaleString()} — {new Date(ev.end_time).toLocaleString()}
                    </p>
                  </CardHeader>
                  <CardContent className="space-y-3 text-sm">
                    <p className="text-muted-foreground">{ev.description}</p>
                    <div className="flex flex-wrap gap-3 text-xs text-muted-foreground">
                      {ev.location && <span className="flex items-center gap-1"><MapPin className="h-3.5 w-3.5" /> {ev.location}</span>}
                      {ev.meeting_url && <span className="flex items-center gap-1"><Video className="h-3.5 w-3.5" /> Online link</span>}
                    </div>
                    <div className="flex items-center justify-between pt-2">
                      <span className="text-xs text-muted-foreground">{ev.registered_count} registered</span>
                      {ev.my_status ? (
                        <Badge>{ev.my_status}</Badge>
                      ) : (
                        <Button size="sm" onClick={() => registerEvent.mutate(ev.id)}>Register</Button>
                      )}
                    </div>
                  </CardContent>
                </Card>
              ))}
            </div>
          )}
        </div>
      ) : (
        <div className="space-y-6">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Create Poll</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <Input placeholder="Poll Question" value={pollQ} onChange={(e) => setPollQ(e.target.value)} />
              <Input placeholder="Comma-separated options (e.g. Friday 3pm, Monday 10am)" value={pollOpts} onChange={(e) => setPollOpts(e.target.value)} />
              <div className="flex items-center justify-between">
                <label className="text-xs flex items-center gap-2">
                  <input type="checkbox" checked={multiChoice} onChange={(e) => setMultiChoice(e.target.checked)} />
                  Allow multiple choices
                </label>
                <Button disabled={!pollQ.trim()} onClick={() => createPoll.mutate()}>Launch Poll</Button>
              </div>
            </CardContent>
          </Card>

          <div className="grid md:grid-cols-2 gap-4">
            {polls?.map((poll) => (
              <Card key={poll.id}>
                <CardHeader>
                  <CardTitle className="text-base">{poll.question}</CardTitle>
                  <p className="text-xs text-muted-foreground">{poll.total_votes} total votes</p>
                </CardHeader>
                <CardContent className="space-y-2">
                  {poll.options.map((opt) => {
                    const pct = poll.total_votes > 0 ? Math.round((opt.votes_count / poll.total_votes) * 100) : 0
                    const voted = poll.my_voted_option_ids.includes(opt.id)
                    return (
                      <button
                        key={opt.id}
                        disabled={poll.my_voted_option_ids.length > 0 || poll.is_closed}
                        onClick={() => votePoll.mutate({ pollId: poll.id, optionId: opt.id })}
                        className={`w-full text-left rounded-lg border p-2.5 text-sm transition-colors ${
                          voted ? 'border-primary bg-primary/5' : 'hover:bg-accent'
                        }`}
                      >
                        <div className="flex justify-between font-medium">
                          <span>{opt.option_text}</span>
                          <span>{pct}% ({opt.votes_count})</span>
                        </div>
                        <div className="mt-1.5 h-1.5 rounded-full bg-muted overflow-hidden">
                          <div className="h-full bg-primary" style={{ width: `${pct}%` }} />
                        </div>
                      </button>
                    )
                  })}
                </CardContent>
              </Card>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
