import { useQuery } from '@tanstack/react-query'
import { Search } from 'lucide-react'
import { useSearchParams } from 'react-router-dom'
import { Badge, Card, CardContent, CardHeader, CardTitle, EmptyState } from '@/components/ui/primitives'
import { apiRequest } from '@/services/api'
import { useAppStore } from '@/stores/useAppStore'

interface SearchResponse {
  query: string
  results: {
    users?: Array<{ id: string; full_name: string; designation: string }>
    posts?: Array<{ id: string; title: string; content: string; post_type: string }>
    communities?: Array<{ id: string; name: string; description: string; member_count: number }>
    events?: Array<{ id: string; title: string; location: string; start_time: string }>
    hashtags?: Array<{ id: string; tag: string; usage_count: number }>
    resources?: Array<{ id: string; title: string; file_name: string }>
  }
}

export function SearchPage() {
  const [params] = useSearchParams()
  const q = params.get('q') || ''
  const { activeOrgId } = useAppStore()

  const { data, isLoading } = useQuery({
    queryKey: ['search', activeOrgId, q],
    queryFn: () => apiRequest<SearchResponse>(`/search?q=${encodeURIComponent(q)}`),
    enabled: Boolean(activeOrgId && q.trim()),
  })

  if (!q.trim()) {
    return (
      <EmptyState
        icon={<Search className="h-6 w-6" />}
        title="Search IntraSocial"
        description="Use the top search bar to find people, posts, communities, events, hashtags, and resources."
      />
    )
  }

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-bold tracking-tight">Search results for &ldquo;{q}&rdquo;</h1>
      {isLoading && <Card className="p-6 text-sm text-muted-foreground">Searching organization...</Card>}

      {data && (
        <div className="grid md:grid-cols-2 gap-4">
          {Object.entries(data.results).map(([section, items]) => (
            <Card key={section}>
              <CardHeader>
                <CardTitle className="text-base capitalize">{section} ({items?.length || 0})</CardTitle>
              </CardHeader>
              <CardContent className="space-y-2 text-sm">
                {(!items || items.length === 0) && <p className="text-muted-foreground text-xs">No matches.</p>}
                {items?.map((item: Record<string, unknown>, idx) => (
                  <div key={String(item.id || idx)} className="border-b pb-2 last:border-b-0">
                    <div className="font-medium">
                      {String(item.full_name || item.title || item.name || (item.tag ? `#${item.tag}` : ''))}
                    </div>
                    {Boolean(item.content || item.description || item.designation || item.file_name) && (
                      <p className="text-xs text-muted-foreground truncate">
                        {String(item.content || item.description || item.designation || item.file_name)}
                      </p>
                    )}
                    {Boolean(item.post_type) && <Badge variant="outline">{String(item.post_type)}</Badge>}
                  </div>
                ))}
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  )
}
