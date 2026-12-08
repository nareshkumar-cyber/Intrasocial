import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import type { MembershipSummary, UserProfile } from '@/types'

interface AppState {
  accessToken: string | null
  profile: UserProfile | null
  memberships: MembershipSummary[]
  activeOrgId: string | null
  theme: 'light' | 'dark'
  setSession: (token: string | null) => void
  setMe: (profile: UserProfile | null, memberships: MembershipSummary[]) => void
  setActiveOrgId: (orgId: string | null) => void
  toggleTheme: () => void
  logout: () => void
}

export const useAppStore = create<AppState>()(
  persist(
    (set, get) => ({
      accessToken: null,
      profile: null,
      memberships: [],
      activeOrgId: null,
      theme: 'light',
      setSession: (accessToken) => set({ accessToken }),
      setMe: (profile, memberships) => {
        const current = get().activeOrgId
        const validCurrent = memberships.some((m) => m.organization_id === current)
        set({
          profile,
          memberships,
          activeOrgId: validCurrent ? current : memberships[0]?.organization_id ?? null,
        })
      },
      setActiveOrgId: (activeOrgId) => set({ activeOrgId }),
      toggleTheme: () => {
        const next = get().theme === 'light' ? 'dark' : 'light'
        document.documentElement.classList.toggle('dark', next === 'dark')
        set({ theme: next })
      },
      logout: () => set({ accessToken: null, profile: null, memberships: [], activeOrgId: null }),
    }),
    {
      name: 'intrasocial-store',
      partialize: (state) => ({
        accessToken: state.accessToken,
        activeOrgId: state.activeOrgId,
        theme: state.theme,
      }),
    },
  ),
)
