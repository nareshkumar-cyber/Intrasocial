import { useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import {
  Bookmark,
  Download,
  FileText,
  Film,
  Heart,
  Image as ImageIcon,
  MessageCircle,
  Paperclip,
  Pencil,
  Pin,
  QrCode,
  Send,
  Share2,
  Sparkles,
  Trash2,
  Users,
  Wifi,
  X,
} from 'lucide-react'
import { Badge, Button, Card, CardContent, EmptyState, Input, Textarea } from '@/components/ui/primitives'
import { apiRequest, resolveBackendUrl, uploadWithProgress } from '@/services/api'
import { useAppStore } from '@/stores/useAppStore'
import type { CommentItem, PostItem, PostMediaItem, ResourceItem } from '@/types'

interface PresenceResponse {
  connected_users_count: number
  total_members_count: number
  members: Array<{
    user_id: string
    full_name: string
    username: string
    avatar_url?: string | null
    designation: string
    lan_role: string
    online: boolean
    last_activity?: string | null
  }>
}

interface NetworkSummary {
  host_ip: string | null
  frontend_url: string | null
  network_status: string
}

function initials(name: string) {
  return name
    .split(' ')
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() || '')
    .join('')
}

function formatBytes(bytes: number) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export function FeedPage({ mode = 'latest' }: { mode?: 'latest' | 'popular' | 'bookmarks' | 'explore' }) {
  const qc = useQueryClient()
  const { activeOrgId, profile } = useAppStore()
  const fileInputRef = useRef<HTMLInputElement>(null)

  const [feedType, setFeedType] = useState<'latest' | 'popular' | 'following' | 'department' | 'bookmarks'>(
    mode === 'bookmarks' ? 'bookmarks' : mode === 'explore' ? 'popular' : 'latest',
  )
  const [title, setTitle] = useState('')
  const [content, setContent] = useState('')
  const [postType, setPostType] = useState<'text' | 'image' | 'video' | 'document' | 'announcement'>('text')
  const [visibility, setVisibility] = useState('organization')
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [previewUrl, setPreviewUrl] = useState<string | null>(null)
  const [uploadProgress, setUploadProgress] = useState<number | null>(null)
  const [composerError, setComposerError] = useState<string | null>(null)
  const [expandedComments, setExpandedComments] = useState<Record<string, boolean>>({})
  const [commentInputs, setCommentInputs] = useState<Record<string, string>>({})
  const [editingPostId, setEditingPostId] = useState<string | null>(null)
  const [editDraft, setEditDraft] = useState('')
  const [aiTip, setAiTip] = useState<string | null>(null)

  const { data: posts, isLoading, error } = useQuery({
    queryKey: ['feed', activeOrgId, feedType],
    queryFn: () => apiRequest<PostItem[]>(`/social/feed?feed_type=${feedType}`),
    enabled: Boolean(activeOrgId),
    // Poll so posts from other members on the network appear without a refresh.
    refetchInterval: 10_000,
  })

  const { data: presence } = useQuery({
    queryKey: ['network-presence'],
    queryFn: () => apiRequest<PresenceResponse>('/network/presence', { skipOrgHeader: true }),
    refetchInterval: 10_000,
  })

  const { data: netStatus } = useQuery({
    queryKey: ['network-status'],
    queryFn: () => apiRequest<NetworkSummary>('/network/status', { skipOrgHeader: true }),
    refetchInterval: 15_000,
  })

  const onlineUserIds = new Set(presence?.members.filter((m) => m.online).map((m) => m.user_id) || [])

  const pickMediaFile = (accept: string, nextType: 'image' | 'video' | 'document') => {
    setPostType(nextType)
    if (fileInputRef.current) {
      fileInputRef.current.accept = accept
      fileInputRef.current.click()
    }
  }

  const handleFileChange = (file: File | null) => {
    if (previewUrl) URL.revokeObjectURL(previewUrl)
    setSelectedFile(file)
    setComposerError(null)
    if (!file) {
      setPreviewUrl(null)
      return
    }
    if (file.type.startsWith('image/')) {
      setPostType('image')
      setPreviewUrl(URL.createObjectURL(file))
    } else if (file.type.startsWith('video/')) {
      setPostType('video')
      setPreviewUrl(URL.createObjectURL(file))
    } else {
      setPostType('document')
      setPreviewUrl(null)
    }
  }

  const clearAttachment = () => {
    if (previewUrl) URL.revokeObjectURL(previewUrl)
    setSelectedFile(null)
    setPreviewUrl(null)
    setUploadProgress(null)
    if (postType !== 'announcement') setPostType('text')
  }

  const createPost = useMutation({
    mutationFn: async () => {
      setComposerError(null)
      let mediaPayload: Array<{
        media_type: 'image' | 'video' | 'document'
        storage_path: string
        file_name: string
        mime_type: string
        file_size_bytes: number
      }> = []

      if (selectedFile) {
        const form = new FormData()
        form.append('file', selectedFile)
        form.append('title', title.trim() || selectedFile.name)
        form.append('visibility', visibility === 'followers' ? 'organization' : visibility)
        setUploadProgress(0)
        const uploaded = await uploadWithProgress<ResourceItem>('/resources/upload', form, (pct) => setUploadProgress(pct))
        const mediaType: 'image' | 'video' | 'document' = selectedFile.type.startsWith('image/')
          ? 'image'
          : selectedFile.type.startsWith('video/')
          ? 'video'
          : 'document'
        mediaPayload = [
          {
            media_type: mediaType,
            storage_path: uploaded.id,
            file_name: uploaded.file_name,
            mime_type: uploaded.mime_type,
            file_size_bytes: uploaded.file_size_bytes,
          },
        ]
      }

      const caption = content.trim() || (selectedFile ? `Shared ${selectedFile.name}` : '')
      return apiRequest<PostItem>('/social/posts', {
        method: 'POST',
        body: JSON.stringify({
          title: title.trim(),
          content: caption,
          post_type: postType,
          visibility,
          media: mediaPayload,
        }),
      })
    },
    onSuccess: () => {
      setTitle('')
      setContent('')
      setAiTip(null)
      clearAttachment()
      qc.invalidateQueries({ queryKey: ['feed', activeOrgId] })
      qc.invalidateQueries({ queryKey: ['resources', activeOrgId] })
    },
    onError: (err) => {
      setUploadProgress(null)
      setComposerError(err instanceof Error ? err.message : 'Unable to publish post.')
    },
  })

  const reactPost = useMutation({
    mutationFn: ({ id, reaction_type }: { id: string; reaction_type: string }) =>
      apiRequest(`/social/posts/${id}/reactions`, {
        method: 'POST',
        body: JSON.stringify({ reaction_type }),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['feed', activeOrgId] }),
  })

  const toggleBookmark = useMutation({
    mutationFn: ({ id, bookmarked }: { id: string; bookmarked: boolean }) =>
      apiRequest(`/social/posts/${id}/bookmark`, { method: bookmarked ? 'DELETE' : 'POST' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['feed', activeOrgId] }),
  })

  const sharePost = useMutation({
    mutationFn: (id: string) =>
      apiRequest(`/social/posts/${id}/share`, { method: 'POST', body: JSON.stringify({ shared_note: '' }) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['feed', activeOrgId] }),
  })

  const deletePost = useMutation({
    mutationFn: (id: string) => apiRequest(`/social/posts/${id}`, { method: 'DELETE' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['feed', activeOrgId] }),
  })

  const editPost = useMutation({
    mutationFn: ({ id, content: nextContent }: { id: string; content: string }) =>
      apiRequest(`/social/posts/${id}`, {
        method: 'PATCH',
        body: JSON.stringify({ content: nextContent }),
      }),
    onSuccess: () => {
      setEditingPostId(null)
      setEditDraft('')
      qc.invalidateQueries({ queryKey: ['feed', activeOrgId] })
    },
  })

  const pinPost = useMutation({
    mutationFn: (id: string) => apiRequest(`/social/posts/${id}/pin`, { method: 'POST' }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['feed', activeOrgId] }),
  })

  const improveWithAI = async () => {
    if (!content.trim()) return
    try {
      const res = await apiRequest<{ result: string; status: string; detail?: string }>('/ai/assistant/draft', {
        method: 'POST',
        body: JSON.stringify({ task: 'improve_post', text: content }),
      })
      if (res.status === 'configured' && res.result) {
        setContent(res.result)
        setAiTip('Caption enhanced with AI Assistant.')
      } else {
        setAiTip(res.detail || 'AI LLM provider is currently unconfigured.')
      }
    } catch (e) {
      setAiTip(e instanceof Error ? e.message : 'AI assistant unavailable')
    }
  }

  return (
    <div className="grid xl:grid-cols-[minmax(0,640px)_300px] gap-6 justify-center">
      {/* Main Instagram Feed Column */}
      <div className="space-y-5 min-w-0">
        {/* Stories / Online Connected Members Strip */}
        <Card className="overflow-hidden border shadow-sm">
          <CardContent className="p-3.5">
            <div className="flex items-center justify-between mb-2.5">
              <div className="flex items-center gap-2 text-xs font-semibold">
                <span className="h-2 w-2 rounded-full bg-emerald-500 animate-pulse" />
                <span>
                  {presence?.connected_users_count ?? 0} Online · {presence?.total_members_count ?? 0} Connected
                </span>
              </div>
              <Link to="/app/network" className="text-xs font-medium text-primary hover:underline flex items-center gap-1">
                <QrCode className="h-3.5 w-3.5" /> Invite via QR
              </Link>
            </div>

            <div className="flex gap-3.5 overflow-x-auto pb-1">
              <Link to="/app/network" className="flex flex-col items-center gap-1 shrink-0 w-16 group">
                <div className="h-14 w-14 rounded-full ig-gradient flex items-center justify-center text-white shadow-sm group-hover:scale-105 transition-transform">
                  <QrCode className="h-6 w-6" />
                </div>
                <span className="text-[11px] font-medium truncate w-full text-center">Invite</span>
              </Link>

              {presence?.members.map((m) => (
                <div key={m.user_id} className="flex flex-col items-center gap-1 shrink-0 w-16">
                  <div className="relative">
                    <div className={`h-14 w-14 rounded-full flex items-center justify-center ${m.online ? 'ig-ring' : 'p-[2px] bg-border'}`}>
                      <div className="h-full w-full rounded-full bg-card flex items-center justify-center font-bold text-sm">
                        {initials(m.full_name)}
                      </div>
                    </div>
                    <span
                      title={m.online ? 'Online now' : 'Offline / Idle'}
                      className={`absolute bottom-0 right-0 h-3.5 w-3.5 rounded-full border-2 border-card ${
                        m.online ? 'bg-emerald-500' : 'bg-muted-foreground/40'
                      }`}
                    />
                  </div>
                  <span className="text-[11px] font-medium truncate w-full text-center">{m.full_name.split(' ')[0]}</span>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>

        {/* Feed Filter Pills */}
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h1 className="text-lg font-bold tracking-tight">
            {mode === 'bookmarks' ? 'Saved Posts' : mode === 'explore' ? 'Explore LAN' : 'Home Feed'}
          </h1>
          {mode !== 'bookmarks' && (
            <div className="flex flex-wrap gap-1.5">
              {(['latest', 'popular', 'following', 'department'] as const).map((t) => (
                <button
                  key={t}
                  type="button"
                  onClick={() => setFeedType(t)}
                  className={`px-3 py-1 rounded-full text-xs font-medium transition-colors ${
                    feedType === t
                      ? 'ig-gradient text-white shadow-sm'
                      : 'bg-secondary text-secondary-foreground hover:bg-accent'
                  }`}
                >
                  {t.charAt(0).toUpperCase() + t.slice(1)}
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Instagram-Style Photo / Video / File Composer */}
        {mode !== 'bookmarks' && (
          <Card className="border shadow-sm">
            <CardContent className="p-4 space-y-3">
              <div className="flex items-center gap-3">
                <div className="h-9 w-9 rounded-full ig-gradient text-white flex items-center justify-center font-bold text-xs shrink-0">
                  {initials(profile?.full_name || 'You')}
                </div>
                <Input
                  placeholder="Optional headline or location..."
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  className="h-9 rounded-full bg-muted/50 border-0"
                />
              </div>

              <Textarea
                rows={2}
                placeholder="Write a caption, share an update, or tag #topics..."
                value={content}
                onChange={(e) => setContent(e.target.value)}
                className="resize-none bg-muted/30"
              />

              <input
                ref={fileInputRef}
                type="file"
                className="hidden"
                onChange={(e) => handleFileChange(e.target.files?.[0] || null)}
              />

              {selectedFile && (
                <div className="relative rounded-xl border bg-muted/30 p-3">
                  <Button
                    type="button"
                    size="icon"
                    variant="secondary"
                    className="absolute top-2 right-2 h-7 w-7 rounded-full z-10"
                    onClick={clearAttachment}
                  >
                    <X className="h-3.5 w-3.5" />
                  </Button>
                  {previewUrl && selectedFile.type.startsWith('image/') && (
                    <img src={previewUrl} alt="Preview" className="max-h-72 w-full object-cover rounded-lg" />
                  )}
                  {previewUrl && selectedFile.type.startsWith('video/') && (
                    <video src={previewUrl} controls className="max-h-72 w-full rounded-lg bg-black" />
                  )}
                  {!previewUrl && (
                    <div className="flex items-center gap-3 pr-8">
                      <FileText className="h-8 w-8 text-primary shrink-0" />
                      <div className="min-w-0">
                        <p className="text-sm font-medium truncate">{selectedFile.name}</p>
                        <p className="text-xs text-muted-foreground">{formatBytes(selectedFile.size)}</p>
                      </div>
                    </div>
                  )}
                </div>
              )}

              {uploadProgress !== null && (
                <div className="space-y-1">
                  <div className="flex justify-between text-xs text-muted-foreground">
                    <span>Uploading media to local server...</span>
                    <span>{uploadProgress}%</span>
                  </div>
                  <div className="h-1.5 w-full rounded-full bg-muted overflow-hidden">
                    <div className="h-full ig-gradient transition-all" style={{ width: `${uploadProgress}%` }} />
                  </div>
                </div>
              )}

              {composerError && <div className="rounded-md bg-destructive/10 text-destructive p-2 text-xs">{composerError}</div>}
              {aiTip && <div className="text-xs text-muted-foreground">{aiTip}</div>}

              <div className="flex flex-wrap items-center justify-between gap-2 pt-1 border-t">
                <div className="flex flex-wrap items-center gap-1.5">
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    className="gap-1.5 text-xs"
                    onClick={() => pickMediaFile('image/*', 'image')}
                  >
                    <ImageIcon className="h-4 w-4 text-emerald-600" /> Photo
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    className="gap-1.5 text-xs"
                    onClick={() => pickMediaFile('video/*', 'video')}
                  >
                    <Film className="h-4 w-4 text-purple-600" /> Video
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    className="gap-1.5 text-xs"
                    onClick={() => pickMediaFile('.pdf,.doc,.docx,.txt,.zip,.png,.jpg,.mp4', 'document')}
                  >
                    <Paperclip className="h-4 w-4 text-blue-600" /> File
                  </Button>
                  <select
                    value={visibility}
                    onChange={(e) => setVisibility(e.target.value)}
                    className="h-8 rounded-full border bg-background px-2.5 text-xs"
                  >
                    <option value="organization">All Members</option>
                    <option value="department">Department</option>
                    <option value="followers">Followers</option>
                    <option value="private">Private</option>
                  </select>
                </div>

                <div className="flex items-center gap-2">
                  <Button type="button" size="sm" variant="ghost" onClick={improveWithAI} className="gap-1 text-xs">
                    <Sparkles className="h-3.5 w-3.5" /> Polish
                  </Button>
                  <Button
                    size="sm"
                    disabled={(!content.trim() && !selectedFile) || createPost.isPending}
                    onClick={() => createPost.mutate()}
                    className="ig-gradient text-white border-0 rounded-full px-4 gap-1.5"
                  >
                    <Send className="h-3.5 w-3.5" />
                    {createPost.isPending ? 'Sharing...' : 'Share'}
                  </Button>
                </div>
              </div>
            </CardContent>
          </Card>
        )}

        {/* Loading / Empty / Error */}
        {isLoading && <Card className="p-8 text-center text-sm text-muted-foreground">Loading feed...</Card>}
        {error && (
          <Card className="p-4 text-sm text-destructive border-destructive/40">
            {error instanceof Error ? error.message : 'Unable to load feed. Ensure you have an active workspace on Onboarding.'}
          </Card>
        )}
        {!isLoading && posts && posts.length === 0 && (
          <EmptyState
            icon={<ImageIcon className="h-6 w-6" />}
            title="No posts on this network yet"
            description="Share the first photo, video, file, or update with everyone connected to your LAN."
          />
        )}

        {/* Instagram Post Cards */}
        {posts?.map((post) => {
          const isOnline = onlineUserIds.has(post.author.id)
          const isLiked = Boolean(post.my_reaction)
          return (
            <Card key={post.id} className="overflow-hidden border shadow-sm">
              {/* Author Header */}
              <div className="px-4 py-3 flex items-center justify-between gap-3">
                <div className="flex items-center gap-3 min-w-0">
                  <div className={`h-10 w-10 rounded-full flex items-center justify-center shrink-0 ${isOnline ? 'ig-ring' : 'p-[1.5px] bg-border'}`}>
                    <div className="h-full w-full rounded-full bg-card flex items-center justify-center font-bold text-xs">
                      {initials(post.author.full_name)}
                    </div>
                  </div>
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5">
                      <span className="font-semibold text-sm truncate">{post.author.full_name}</span>
                      {post.is_pinned && <Pin className="h-3.5 w-3.5 text-primary shrink-0" />}
                    </div>
                    <p className="text-[11px] text-muted-foreground truncate">
                      {new Date(post.created_at).toLocaleString()} · {post.visibility}
                      {post.is_edited ? ' · (edited)' : ''}
                    </p>
                  </div>
                </div>
                <div className="flex items-center gap-1">
                  <Badge variant="outline" className="text-[10px] capitalize">{post.post_type}</Badge>
                  {post.author.id === profile?.id && (
                    <Button
                      size="icon"
                      variant="ghost"
                      className="h-8 w-8"
                      onClick={() => {
                        setEditingPostId(post.id)
                        setEditDraft(post.content)
                      }}
                      title="Edit post"
                    >
                      <Pencil className="h-3.5 w-3.5" />
                    </Button>
                  )}
                  {(post.author.id === profile?.id || profile?.is_platform_super_admin) && (
                    <>
                      <Button size="icon" variant="ghost" className="h-8 w-8" onClick={() => pinPost.mutate(post.id)} title="Pin post">
                        <Pin className="h-3.5 w-3.5" />
                      </Button>
                      <Button size="icon" variant="ghost" className="h-8 w-8 text-destructive" onClick={() => deletePost.mutate(post.id)} title="Delete post">
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    </>
                  )}
                </div>
              </div>

              {/* Media Attachments (Photo / Video / File) */}
              {post.media && post.media.length > 0 && (
                <div className="bg-black/5 dark:bg-black/40 border-y">
                  {post.media.map((m) => (
                    <PostMediaPreview key={m.id} media={m} />
                  ))}
                </div>
              )}

              {/* Instagram Action Bar + Caption + Comments */}
              <CardContent className="p-4 space-y-2.5">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-3">
                    <button
                      type="button"
                      onClick={() => reactPost.mutate({ id: post.id, reaction_type: 'like' })}
                      className={`flex items-center gap-1.5 text-sm font-medium transition-transform active:scale-125 ${
                        isLiked ? 'text-rose-500' : 'text-foreground hover:text-muted-foreground'
                      }`}
                    >
                      <Heart className={`h-5 w-5 ${isLiked ? 'fill-rose-500 text-rose-500' : ''}`} />
                    </button>
                    <button
                      type="button"
                      onClick={() => setExpandedComments((prev) => ({ ...prev, [post.id]: !prev[post.id] }))}
                      className="flex items-center gap-1.5 text-sm text-foreground hover:text-muted-foreground"
                    >
                      <MessageCircle className="h-5 w-5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => sharePost.mutate(post.id)}
                      className="flex items-center gap-1.5 text-sm text-foreground hover:text-muted-foreground"
                    >
                      <Share2 className="h-5 w-5" />
                    </button>
                  </div>
                  <button
                    type="button"
                    onClick={() => toggleBookmark.mutate({ id: post.id, bookmarked: post.is_bookmarked })}
                    className={post.is_bookmarked ? 'text-primary' : 'text-foreground hover:text-muted-foreground'}
                  >
                    <Bookmark className={`h-5 w-5 ${post.is_bookmarked ? 'fill-primary' : ''}`} />
                  </button>
                </div>

                <div className="text-xs font-semibold">
                  {post.likes_count} {post.likes_count === 1 ? 'like' : 'likes'}
                  {post.comments_count > 0 ? ` · ${post.comments_count} comments` : ''}
                  {post.shares_count > 0 ? ` · ${post.shares_count} shares` : ''}
                </div>

                {post.title && <h3 className="font-semibold text-sm">{post.title}</h3>}
                {editingPostId === post.id ? (
                  <div className="space-y-2">
                    <Textarea value={editDraft} onChange={(e) => setEditDraft(e.target.value)} rows={3} />
                    <div className="flex justify-end gap-2">
                      <Button size="sm" variant="ghost" onClick={() => setEditingPostId(null)}>
                        Cancel
                      </Button>
                      <Button
                        size="sm"
                        disabled={!editDraft.trim() || editPost.isPending}
                        onClick={() => editPost.mutate({ id: post.id, content: editDraft.trim() })}
                      >
                        {editPost.isPending ? 'Saving...' : 'Save'}
                      </Button>
                    </div>
                  </div>
                ) : (
                  <p className="text-sm whitespace-pre-wrap leading-relaxed">
                    <span className="font-semibold mr-1.5">{post.author.username || post.author.full_name}</span>
                    {post.content}
                  </p>
                )}

                {post.hashtags.length > 0 && (
                  <div className="flex flex-wrap gap-1.5">
                    {post.hashtags.map((tag) => (
                      <span key={tag} className="text-xs font-medium text-primary">#{tag}</span>
                    ))}
                  </div>
                )}

                {expandedComments[post.id] && (
                  <CommentsSection
                    postId={post.id}
                    draft={commentInputs[post.id] || ''}
                    onDraftChange={(val) => setCommentInputs((prev) => ({ ...prev, [post.id]: val }))}
                    onSubmitted={() => qc.invalidateQueries({ queryKey: ['feed', activeOrgId] })}
                  />
                )}
              </CardContent>
            </Card>
          )
        })}
      </div>

      {/* Desktop Right Rail: Who's Online & LAN Status */}
      <aside className="hidden xl:block space-y-4">
        <Card className="sticky top-20 border shadow-sm">
          <CardContent className="p-4 space-y-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 font-semibold text-sm">
                <Users className="h-4 w-4 text-primary" />
                <span>Connected on LAN</span>
              </div>
              <Badge variant="default" className="ig-gradient border-0 text-white">
                {presence?.connected_users_count ?? 0} Online
              </Badge>
            </div>

            <div className="rounded-lg bg-muted/50 p-2.5 text-xs space-y-1">
              <div className="flex items-center justify-between">
                <span className="text-muted-foreground flex items-center gap-1">
                  <Wifi className="h-3.5 w-3.5 text-emerald-600" /> Host IP
                </span>
                <span className="font-mono font-semibold">{netStatus?.host_ip || 'Detecting...'}</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-muted-foreground">Total Members</span>
                <span className="font-semibold">{presence?.total_members_count ?? 0}</span>
              </div>
            </div>

            <div className="space-y-2 max-h-72 overflow-y-auto">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                Members Online &amp; Recent
              </p>
              {presence?.members.map((m) => (
                <div key={m.user_id} className="flex items-center justify-between gap-2 text-xs">
                  <div className="flex items-center gap-2 min-w-0">
                    <span className={`h-2 w-2 rounded-full shrink-0 ${m.online ? 'bg-emerald-500' : 'bg-muted-foreground/40'}`} />
                    <span className="font-medium truncate">{m.full_name}</span>
                  </div>
                  <span className="text-[10px] text-muted-foreground shrink-0">
                    {m.online ? 'Online' : 'Idle'}
                  </span>
                </div>
              ))}
              {(!presence || presence.members.length === 0) && (
                <p className="text-xs text-muted-foreground">No active members yet.</p>
              )}
            </div>

            <Link to="/app/network" className="block">
              <Button variant="outline" size="sm" className="w-full gap-2">
                <QrCode className="h-4 w-4" /> Open QR &amp; Network Admin
              </Button>
            </Link>
          </CardContent>
        </Card>
      </aside>
    </div>
  )
}

function PostMediaPreview({ media }: { media: PostMediaItem }) {
  const { data } = useQuery({
    queryKey: ['media-signed-url', media.storage_path],
    queryFn: () => apiRequest<{ signed_url: string }>(`/resources/${media.storage_path}/signed-url`),
    staleTime: 180_000,
  })

  const url = data?.signed_url ? resolveBackendUrl(data.signed_url) : null

  if (media.media_type === 'image') {
    return url ? (
      <a href={url} target="_blank" rel="noopener noreferrer" className="block">
        <img src={url} alt={media.file_name} className="w-full max-h-[520px] object-cover" />
      </a>
    ) : (
      <div className="h-56 flex items-center justify-center text-xs text-muted-foreground">Loading photo...</div>
    )
  }

  if (media.media_type === 'video') {
    return url ? (
      <video src={url} controls className="w-full max-h-[480px] bg-black" />
    ) : (
      <div className="h-56 flex items-center justify-center text-xs text-muted-foreground">Loading video...</div>
    )
  }

  return (
    <div className="p-4 flex items-center justify-between gap-3 bg-card">
      <div className="flex items-center gap-3 min-w-0">
        <div className="h-10 w-10 rounded-lg bg-primary/10 text-primary flex items-center justify-center shrink-0">
          <FileText className="h-5 w-5" />
        </div>
        <div className="min-w-0">
          <p className="text-sm font-medium truncate">{media.file_name}</p>
          <p className="text-xs text-muted-foreground">{formatBytes(media.file_size_bytes)}</p>
        </div>
      </div>
      {url && (
        <a href={url} target="_blank" rel="noopener noreferrer">
          <Button size="sm" variant="outline" className="gap-1.5">
            <Download className="h-3.5 w-3.5" /> Download
          </Button>
        </a>
      )}
    </div>
  )
}

function CommentsSection({
  postId,
  draft,
  onDraftChange,
  onSubmitted,
}: {
  postId: string
  draft: string
  onDraftChange: (v: string) => void
  onSubmitted: () => void
}) {
  const qc = useQueryClient()
  const { data: comments } = useQuery({
    queryKey: ['comments', postId],
    queryFn: () => apiRequest<CommentItem[]>(`/social/posts/${postId}/comments`),
  })

  const addComment = useMutation({
    mutationFn: () =>
      apiRequest(`/social/posts/${postId}/comments`, {
        method: 'POST',
        body: JSON.stringify({ content: draft }),
      }),
    onSuccess: () => {
      onDraftChange('')
      qc.invalidateQueries({ queryKey: ['comments', postId] })
      onSubmitted()
    },
  })

  return (
    <div className="pt-3 border-t space-y-2.5 bg-muted/20 rounded-lg p-3">
      <div className="space-y-2">
        {comments?.map((c) => (
          <div key={c.id} className="text-xs border-b pb-2 last:border-b-0">
            <span className="font-semibold">{c.author.full_name}</span>{' '}
            <span className="text-muted-foreground">{new Date(c.created_at).toLocaleString()}</span>
            <p className="mt-0.5 text-sm">{c.content}</p>
          </div>
        ))}
      </div>
      <div className="flex gap-2">
        <Input
          placeholder="Add a comment..."
          value={draft}
          onChange={(e) => onDraftChange(e.target.value)}
        />
        <Button size="sm" disabled={!draft.trim() || addComment.isPending} onClick={() => addComment.mutate()}>
          Post
        </Button>
      </div>
    </div>
  )
}
