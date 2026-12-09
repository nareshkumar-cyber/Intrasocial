import { useEffect } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { AppLayout } from '@/layouts/AppLayout'
import { NetworkGate } from '@/components/NetworkGate'
import { supabase } from '@/lib/supabase'
import { AdminPage } from '@/pages/AdminPage'
import { AIAssistantPage } from '@/pages/AIAssistantPage'
import { CommunitiesPage } from '@/pages/CommunitiesPage'
import { CommunityDetailPage } from '@/pages/CommunityDetailPage'
import { EventsPollsPage } from '@/pages/EventsPollsPage'
import { FeedPage } from '@/pages/FeedPage'
import { LandingPage } from '@/pages/LandingPage'
import { LoginPage } from '@/pages/LoginPage'
import { MessagesPage } from '@/pages/MessagesPage'
import { NetworkAccessPage } from '@/pages/NetworkAccessPage'
import { NotificationsPage } from '@/pages/NotificationsPage'
import { OnboardingPage } from '@/pages/OnboardingPage'
import { ProfilePage } from '@/pages/ProfilePage'
import { RegisterPage } from '@/pages/RegisterPage'
import { ResourcesPage } from '@/pages/ResourcesPage'
import { SearchPage } from '@/pages/SearchPage'
import { SettingsPage } from '@/pages/SettingsPage'
import { apiRequest } from '@/services/api'
import { useAppStore } from '@/stores/useAppStore'
import type { MembershipSummary, UserProfile } from '@/types'

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const accessToken = useAppStore((s) => s.accessToken)
  if (!accessToken) {
    return <Navigate to="/login" replace />
  }
  return <>{children}</>
}

export default function App() {
  const { accessToken, theme, setSession, setMe } = useAppStore()

  useEffect(() => {
    document.documentElement.classList.toggle('dark', theme === 'dark')
  }, [theme])

  useEffect(() => {
    if (!supabase) return
    const { data } = supabase.auth.onAuthStateChange((_event, session) => {
      setSession(session?.access_token ?? null)
    })
    return () => data.subscription.unsubscribe()
  }, [setSession])

  useEffect(() => {
    if (!accessToken) return
    apiRequest<{ profile: UserProfile; memberships: MembershipSummary[] }>('/auth/me', { skipOrgHeader: true })
      .then((me) => setMe(me.profile, me.memberships))
      .catch(() => {
        // handled by individual route error states
      })

    const sendHeartbeat = () => {
      apiRequest('/auth/heartbeat', { method: 'POST', skipOrgHeader: true }).catch(() => {
        // ignore transient network errors
      })
    }
    sendHeartbeat()
    const timer = window.setInterval(sendHeartbeat, 30_000)
    return () => window.clearInterval(timer)
  }, [accessToken, setMe])

  return (
    <NetworkGate>
      <Routes>
        <Route path="/" element={<LandingPage />} />
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />
      <Route path="/join" element={<RegisterPage />} />
      <Route
        path="/onboarding"
        element={
          <ProtectedRoute>
            <OnboardingPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/app"
        element={
          <ProtectedRoute>
            <AppLayout />
          </ProtectedRoute>
        }
      >
        <Route index element={<FeedPage mode="latest" />} />
        <Route path="explore" element={<FeedPage mode="explore" />} />
        <Route path="bookmarks" element={<FeedPage mode="bookmarks" />} />
        <Route path="communities" element={<CommunitiesPage />} />
        <Route path="communities/:communityId" element={<CommunityDetailPage />} />
        <Route path="messages" element={<MessagesPage />} />
        <Route path="events" element={<EventsPollsPage />} />
        <Route path="notifications" element={<NotificationsPage />} />
        <Route path="resources" element={<ResourcesPage />} />
        <Route path="ai" element={<AIAssistantPage />} />
        <Route path="search" element={<SearchPage />} />
        <Route path="profile" element={<ProfilePage />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="network" element={<NetworkAccessPage />} />
        <Route path="admin" element={<AdminPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </NetworkGate>
  )
}
