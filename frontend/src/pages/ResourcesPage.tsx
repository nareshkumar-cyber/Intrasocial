import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Download, FileText, FolderOpen, Trash2, Upload } from 'lucide-react'
import { Badge, Button, Card, CardContent, CardHeader, CardTitle, EmptyState, Input } from '@/components/ui/primitives'
import { apiRequest, resolveBackendUrl, uploadWithProgress } from '@/services/api'
import { useAppStore } from '@/stores/useAppStore'
import type { ResourceItem } from '@/types'

export function ResourcesPage() {
  const qc = useQueryClient()
  const { activeOrgId } = useAppStore()
  const [title, setTitle] = useState('')
  const [visibility, setVisibility] = useState('organization')
  const [file, setFile] = useState<File | null>(null)
  const [uploadError, setUploadError] = useState<string | null>(null)
  const [uploadProgress, setUploadProgress] = useState<number | null>(null)

  const { data: resources, isLoading } = useQuery({
    queryKey: ['resources', activeOrgId],
    queryFn: () => apiRequest<ResourceItem[]>('/resources'),
    enabled: Boolean(activeOrgId),
  })

  const uploadResource = useMutation({
    mutationFn: async () => {
      if (!file) throw new Error('Select a file')
      const form = new FormData()
      form.append('file', file)
      form.append('title', title || file.name)
      form.append('visibility', visibility)
      setUploadProgress(0)
      return uploadWithProgress<ResourceItem>('/resources/upload', form, (pct) => setUploadProgress(pct))
    },
    onSuccess: () => {
      setTitle('')
      setFile(null)
      setUploadError(null)
      setUploadProgress(null)
      qc.invalidateQueries({ queryKey: ['resources', activeOrgId] })
    },
    onError: (err) => {
      setUploadProgress(null)
      setUploadError(err instanceof Error ? err.message : 'Upload failed')
    },
  })

  const deleteResource = useMutation({
    mutationFn: (id: string) => apiRequest(`/resources/${id}`, { method: 'DELETE' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['resources', activeOrgId] }),
  })

  const handleDownload = async (id: string) => {
    const res = await apiRequest<{ signed_url: string }>(`/resources/${id}/signed-url`)
    window.open(resolveBackendUrl(res.signed_url), '_blank', 'noopener,noreferrer')
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Resource Library</h1>
        <p className="text-sm text-muted-foreground">Private organizational documents served via authorization-checked signed URLs.</p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base flex items-center gap-2"><Upload className="h-4 w-4" /> Upload Private Resource</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          {uploadError && <div className="rounded-md bg-destructive/10 text-destructive p-2.5 text-sm">{uploadError}</div>}
          <div className="grid sm:grid-cols-3 gap-3">
            <Input placeholder="Resource Title" value={title} onChange={(e) => setTitle(e.target.value)} />
            <select
              value={visibility}
              onChange={(e) => setVisibility(e.target.value)}
              className="h-9 rounded-md border bg-background px-3 text-sm"
            >
              <option value="organization">Organization-wide</option>
              <option value="department">Department-only</option>
              <option value="private">Private</option>
            </select>
            <Input type="file" onChange={(e) => setFile(e.target.files?.[0] || null)} />
          </div>
          {uploadProgress !== null && (
            <div className="space-y-1">
              <div className="flex justify-between text-xs text-muted-foreground">
                <span>Uploading to local storage...</span>
                <span>{uploadProgress}%</span>
              </div>
              <div className="h-2 w-full rounded-full bg-muted overflow-hidden">
                <div className="h-full bg-primary transition-all" style={{ width: `${uploadProgress}%` }} />
              </div>
            </div>
          )}
          <div className="flex justify-end">
            <Button disabled={!file || uploadResource.isPending} onClick={() => uploadResource.mutate()}>
              {uploadResource.isPending ? 'Uploading...' : 'Upload Resource'}
            </Button>
          </div>
        </CardContent>
      </Card>

      {isLoading && <Card className="p-6 text-sm text-muted-foreground">Loading resources...</Card>}

      {!isLoading && resources?.length === 0 && (
        <EmptyState icon={<FolderOpen className="h-6 w-6" />} title="No resources uploaded" description="Upload PDFs, DOCX files, slides, or images to share securely." />
      )}

      <div className="grid md:grid-cols-2 gap-4">
        {resources?.map((r) => (
          <Card key={r.id}>
            <CardContent className="pt-5 flex items-start justify-between gap-3">
              <div className="space-y-1 min-w-0">
                <div className="flex items-center gap-2">
                  <FileText className="h-4 w-4 text-primary shrink-0" />
                  <span className="font-semibold text-sm truncate">{r.title}</span>
                </div>
                <p className="text-xs text-muted-foreground truncate">
                  {r.file_name} · {(r.file_size_bytes / 1024).toFixed(1)} KB
                </p>
                <div className="flex gap-1.5 pt-1">
                  <Badge variant="outline">{r.visibility}</Badge>
                  <Badge variant="secondary">scan: {r.scan_status}</Badge>
                </div>
              </div>
              <div className="flex gap-1 shrink-0">
                <Button size="icon" variant="outline" title="Download via signed URL" onClick={() => handleDownload(r.id)}>
                  <Download className="h-4 w-4" />
                </Button>
                <Button size="icon" variant="ghost" title="Delete" onClick={() => deleteResource.mutate(r.id)}>
                  <Trash2 className="h-4 w-4 text-destructive" />
                </Button>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  )
}
