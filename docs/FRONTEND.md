# IntraSocial Frontend Guide

The frontend is built with **React 18**, **TypeScript**, **Vite**, **Tailwind CSS**, **TanStack Query**, **Zustand**, **React Hook Form**, and **Zod**.

## Directory Structure

```text
frontend/src/
├── components/ui/primitives.tsx   # Reusable Button, Card, Input, Textarea, Badge, EmptyState
├── layouts/AppLayout.tsx          # Responsive sidebar, mobile drawer, org switcher, search bar, theme toggle
├── lib/
│   ├── supabase.ts                # Supabase JS client (reads VITE_SUPABASE_URL & VITE_SUPABASE_ANON_KEY)
│   └── utils.ts                   # cn() Tailwind class helper
├── services/api.ts                # Typed fetch wrapper attaching Bearer token & X-Organization-Id
├── stores/useAppStore.ts          # Zustand store (accessToken, profile, memberships, activeOrgId, theme)
├── types/index.ts                 # TypeScript interfaces matching backend Pydantic schemas
├── pages/                         # All application pages
├── App.tsx                        # Router, ProtectedRoute guard, auth state sync
└── main.tsx                       # QueryClientProvider + BrowserRouter entrypoint
```

## Pages & Routes

| Route | Component | Purpose |
| :--- | :--- | :--- |
| `/` | `LandingPage` | Public overview of IntraSocial |
| `/login` | `LoginPage` | Email/password login + password reset via Supabase Auth |
| `/register` | `RegisterPage` | Account registration with email verification |
| `/onboarding` | `OnboardingPage` | Create a new organization or accept an invitation token |
| `/app` | `FeedPage` | Main social feed (`latest`, `popular`, `following`, `department`), compose, reactions, comments, bookmarks |
| `/app/explore` | `FeedPage` | Popular organization-wide posts |
| `/app/bookmarks` | `FeedPage` | Saved bookmarks |
| `/app/communities` | `CommunitiesPage` | Browse, create, and join communities |
| `/app/communities/:communityId` | `CommunityDetailPage` | Community feed, members list, and join-request approval |
| `/app/messages` | `MessagesPage` | Real-time 1:1, group, and community channel chat via WebSockets |
| `/app/events` | `EventsPollsPage` | Event scheduling/registration and single/multi-choice polls |
| `/app/notifications` | `NotificationsPage` | Notification inbox and mark-read actions |
| `/app/resources` | `ResourcesPage` | Upload private files and download via short-lived signed URLs |
| `/app/ai` | `AIAssistantPage` | Organization RAG assistant with citations + knowledge indexing |
| `/app/search` | `SearchPage` | Unified search across users, posts, communities, events, hashtags, resources |
| `/app/profile` | `ProfilePage` | Profile editor and active session revocation |
| `/app/settings` | `SettingsPage` | Theme, notification preferences, org policies, and member invitations |
| `/app/admin` | `AdminPage` | Organization analytics, AI moderation queue, departments, and audit logs |

## Commands

```bash
cd intrasocial/frontend
npm install
npm run dev      # Start Vite dev server
npm run test     # Run Vitest unit tests
npm run build    # TypeScript check (tsc -b) + production bundle
```
