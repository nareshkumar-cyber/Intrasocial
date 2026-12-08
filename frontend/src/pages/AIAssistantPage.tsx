import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { Bot, BookOpen, Send } from 'lucide-react'
import { Badge, Button, Card, CardContent, CardHeader, CardTitle, Input, Textarea } from '@/components/ui/primitives'
import { apiRequest } from '@/services/api'

interface Citation {
  source_title: string
  similarity_score: number
  rerank_score: number
  excerpt: string
}

interface AskResponse {
  conversation_id: string
  answer: string
  model_used: string
  llm_status: string
  latency_ms: number
  citations: Citation[]
}

export function AIAssistantPage() {
  const [question, setQuestion] = useState('')
  const [conversationId, setConversationId] = useState<string | null>(null)
  const [history, setHistory] = useState<Array<{ q: string; res: AskResponse }>>([])
  const [kbTitle, setKbTitle] = useState('')
  const [kbText, setKbText] = useState('')
  const [kbNotice, setKbNotice] = useState<string | null>(null)

  const askMutation = useMutation({
    mutationFn: () =>
      apiRequest<AskResponse>('/ai/assistant/ask', {
        method: 'POST',
        body: JSON.stringify({ question, conversation_id: conversationId }),
      }),
    onSuccess: (res) => {
      setConversationId(res.conversation_id)
      setHistory((prev) => [...prev, { q: question, res }])
      setQuestion('')
    },
  })

  const indexMutation = useMutation({
    mutationFn: () =>
      apiRequest('/ai/knowledge/index', {
        method: 'POST',
        body: JSON.stringify({
          source_type: 'resource',
          source_id: crypto.randomUUID(),
          title: kbTitle,
          text_content: kbText,
          visibility: 'organization',
        }),
      }),
    onSuccess: () => {
      setKbTitle('')
      setKbText('')
      setKbNotice('Knowledge document indexed into organization vector store.')
    },
  })

  return (
    <div className="grid lg:grid-cols-3 gap-6">
      <div className="lg:col-span-2 space-y-4">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Bot className="h-5 w-5 text-primary" /> Organizational AI Assistant (RAG)
            </CardTitle>
            <p className="text-xs text-muted-foreground">
              Answers strictly from documents, announcements, and community knowledge you have permission to access.
            </p>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="space-y-4 max-h-[480px] overflow-y-auto">
              {history.length === 0 && (
                <div className="rounded-lg border border-dashed p-6 text-sm text-muted-foreground text-center">
                  Try asking: &ldquo;Show me the previous AI workshops&rdquo; or &ldquo;Summarize recent department announcements&rdquo;.
                </div>
              )}
              {history.map((item, idx) => (
                <div key={idx} className="space-y-2 border-b pb-4 last:border-b-0">
                  <div className="font-medium text-sm">You: {item.q}</div>
                  <div className="rounded-lg bg-muted/40 p-3 text-sm whitespace-pre-wrap">{item.res.answer}</div>
                  <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
                    <Badge variant="outline">model: {item.res.model_used}</Badge>
                    <Badge variant="secondary">llm: {item.res.llm_status}</Badge>
                    <span>{item.res.latency_ms} ms</span>
                  </div>
                  {item.res.citations.length > 0 && (
                    <div className="space-y-1 pt-1">
                      <div className="text-xs font-semibold">Verified Citations:</div>
                      {item.res.citations.map((c, cIdx) => (
                        <div key={cIdx} className="text-xs rounded border p-2 bg-card">
                          <span className="font-medium">{c.source_title}</span> (score: {c.rerank_score.toFixed(2)})
                          <p className="text-muted-foreground mt-0.5">{c.excerpt}</p>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>

            <form
              onSubmit={(e) => {
                e.preventDefault()
                if (question.trim()) askMutation.mutate()
              }}
              className="flex gap-2"
            >
              <Input
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder="Ask a question about your organization..."
              />
              <Button type="submit" disabled={!question.trim() || askMutation.isPending}>
                <Send className="h-4 w-4" />
              </Button>
            </form>
          </CardContent>
        </Card>
      </div>

      <Card className="h-fit">
        <CardHeader>
          <CardTitle className="text-base flex items-center gap-2">
            <BookOpen className="h-4 w-4" /> Index Knowledge Text
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <Input placeholder="Document / Workshop Title" value={kbTitle} onChange={(e) => setKbTitle(e.target.value)} />
          <Textarea placeholder="Paste policy, notes, or handbook text to index..." value={kbText} onChange={(e) => setKbText(e.target.value)} />
          {kbNotice && <p className="text-xs text-primary">{kbNotice}</p>}
          <Button
            className="w-full"
            disabled={!kbTitle.trim() || !kbText.trim() || indexMutation.isPending}
            onClick={() => indexMutation.mutate()}
          >
            {indexMutation.isPending ? 'Indexing...' : 'Index to Knowledge Base'}
          </Button>
        </CardContent>
      </Card>
    </div>
  )
}
