export interface UserProfile {
  id: string
  email: string
  full_name: string
  username?: string | null
  avatar_url?: string | null
  bio: string
  designation: string
  academic_or_employee_id: string
  department_label: string
  phone: string
  lan_role?: string
  account_status: string
  is_platform_super_admin: boolean
  last_login_at?: string | null
  created_at: string
}

export interface MembershipSummary {
  organization_id: string
  organization_name: string
  organization_slug: string
  brand_color: string
  logo_url?: string | null
  role_slug: string
  role_name: string
  department_id?: string | null
  status: string
  permissions: string[]
}

export interface Organization {
  id: string
  name: string
  slug: string
  org_type: string
  logo_url?: string | null
  cover_url?: string | null
  brand_color: string
  description: string
  is_active: boolean
  storage_limit_bytes: number
  storage_used_bytes: number
  subscription_tier: string
  created_at: string
}

export interface Department {
  id: string
  organization_id: string
  name: string
  slug: string
  description: string
  head_user_id?: string | null
  created_at: string
}

export interface AuthorSummary {
  id: string
  full_name: string
  username?: string | null
  avatar_url?: string | null
  designation: string
}

export interface PostMediaItem {
  id: string
  media_type: 'image' | 'video' | 'document'
  storage_path: string
  file_name: string
  mime_type: string
  file_size_bytes: number
  sort_order: number
}

export interface PostItem {
  id: string
  organization_id: string
  author: AuthorSummary
  department_id?: string | null
  community_id?: string | null
  post_type: string
  title: string
  content: string
  visibility: string
  is_pinned: boolean
  is_edited: boolean
  moderation_status: string
  likes_count: number
  comments_count: number
  shares_count: number
  reaction_breakdown: Record<string, number>
  my_reaction?: string | null
  is_bookmarked: boolean
  hashtags: string[]
  media?: PostMediaItem[]
  created_at: string
  updated_at: string
}

export interface CommentItem {
  id: string
  post_id: string
  author: AuthorSummary
  parent_comment_id?: string | null
  content: string
  is_edited: boolean
  created_at: string
}

export interface CommunityItem {
  id: string
  organization_id: string
  department_id?: string | null
  name: string
  slug: string
  description: string
  visibility: 'public' | 'private'
  join_policy: 'open' | 'approval_required' | 'invite_only'
  member_count: number
  is_archived: boolean
  my_membership_status?: string | null
  my_role?: string | null
  created_at: string
}

export interface ConversationItem {
  id: string
  organization_id: string
  conversation_type: 'direct' | 'group' | 'community_channel'
  title: string
  community_id?: string | null
  last_message_at?: string | null
  unread_count: number
  created_at: string
}

export interface MessageItem {
  id: string
  organization_id: string
  conversation_id: string
  sender_id: string
  sender_name: string
  sender_avatar?: string | null
  content: string
  message_type: string
  is_edited: boolean
  created_at: string
}

export interface NotificationItem {
  id: string
  notification_type: string
  title: string
  body: string
  entity_type: string
  entity_id?: string | null
  is_read: boolean
  created_at: string
}

export interface EventItem {
  id: string
  title: string
  description: string
  location: string
  meeting_url: string
  start_time: string
  end_time: string
  max_participants?: number | null
  visibility: string
  status: string
  registered_count: number
  my_status?: string | null
}

export interface PollOption {
  id: string
  option_text: string
  sort_order: number
  votes_count: number
}

export interface PollItem {
  id: string
  question: string
  allow_multiple_choices: boolean
  expires_at?: string | null
  is_closed: boolean
  options: PollOption[]
  my_voted_option_ids: string[]
  total_votes: number
  created_at: string
}

export interface ResourceItem {
  id: string
  title: string
  description: string
  file_name: string
  mime_type: string
  file_size_bytes: number
  visibility: string
  scan_status: string
  download_count: number
  created_at: string
}
