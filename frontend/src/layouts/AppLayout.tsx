import { useState } from 'react'
import { Link, NavLink, Outlet, useNavigate } from 'react-router-dom'
import {
  Bell,
  Bookmark,
  Bot,
  Building2,
  Calendar,
  Compass,
  FolderOpen,
  Home,
  LogOut,
  Menu,
  MessageSquare,
  Moon,
  QrCode,
  Search,
  Settings,
  Shield,
  Sun,
  User,
  Users,
  X,
} from 'lucide-react'
import { Button, Input } from '@/components/ui/primitives'
import { supabase } from '@/lib/supabase'
import { useAppStore } from '@/stores/useAppStore'
import { cn } from '@/lib/utils'

const mainNav = [
  { to: '/app', label: 'Home', icon: Home, end: true },
  { to: '/app/explore', label: 'Explore', icon: Compass },
  { to: '/app/communities', label: 'Communities', icon: Users },
  { to: '/app/messages', label: 'Messages', icon: MessageSquare },
  { to: '/app/events', label: 'Events & Polls', icon: Calendar },
  { to: '/app/notifications', label: 'Notifications', icon: Bell },
  { to: '/app/resources', label: 'Resources', icon: FolderOpen },
  { to: '/app/ai', label: 'AI Assistant', icon: Bot },
  { to: '/app/bookmarks', label: 'Bookmarks', icon: Bookmark },
  { to: '/app/profile', label: 'Profile', icon: User },
  { to: '/app/network', label: 'Network & QR', icon: QrCode },
  { to: '/app/settings', label: 'Settings', icon: Settings },
]

export function AppLayout() {
  const [mobileOpen, setMobileOpen] = useState(false)
  const [searchTerm, setSearchTerm] = useState('')
  const navigate = useNavigate()
  const { profile, memberships, activeOrgId, setActiveOrgId, theme, toggleTheme, logout } = useAppStore()
  const activeMembership = memberships.find((m) => m.organization_id === activeOrgId)
  const isAdmin =
    profile?.is_platform_super_admin ||
    activeMembership?.permissions.some((p) => ['org.manage', 'analytics.view', 'content.moderate', 'audit.view'].includes(p))

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault()
    if (searchTerm.trim()) {
      navigate(`/app/search?q=${encodeURIComponent(searchTerm.trim())}`)
      setMobileOpen(false)
    }
  }

  const handleLogout = async () => {
    if (supabase) {
      await supabase.auth.signOut()
    }
    logout()
    navigate('/login')
  }

  const sidebarContent = (
    <div className="flex flex-col h-full p-4 gap-4">
      <div className="flex items-center justify-between">
        <Link to="/app" className="flex items-center gap-2.5 font-bold text-lg tracking-tight">
          <div className="h-8 w-8 rounded-lg ig-gradient text-white flex items-center justify-center shadow-sm">
            <Building2 className="h-4 w-4" />
          </div>
          <span className="ig-text-gradient font-extrabold">IntraSocial</span>
        </Link>
        <Button variant="ghost" size="icon" className="lg:hidden" onClick={() => setMobileOpen(false)}>
          <X className="h-5 w-5" />
        </Button>
      </div>

      {memberships.length > 0 && (
        <div className="space-y-1">
          <label className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
            Active Workspace
          </label>
          <select
            aria-label="Active Organization"
            value={activeOrgId || ''}
            onChange={(e) => setActiveOrgId(e.target.value)}
            className="w-full h-9 rounded-md border bg-background px-2.5 text-sm font-medium"
          >
            {memberships.map((m) => (
              <option key={m.organization_id} value={m.organization_id}>
                {m.organization_name} ({m.role_name})
              </option>
            ))}
          </select>
        </div>
      )}

      <nav className="flex-1 space-y-1 overflow-y-auto">
        {mainNav.map((item) => {
          const Icon = item.icon
          return (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                cn(
                  'flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors',
                  isActive
                    ? 'bg-primary/10 text-primary'
                    : 'text-muted-foreground hover:bg-accent hover:text-foreground',
                )
              }
            >
              <Icon className="h-4 w-4" />
              <span>{item.label}</span>
            </NavLink>
          )
        })}

        {isAdmin && (
          <div className="pt-3 mt-3 border-t space-y-1">
            <div className="px-3 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
              Administration
            </div>
            <NavLink
              to="/app/admin"
              onClick={() => setMobileOpen(false)}
              className={({ isActive }) =>
                cn(
                  'flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors',
                  isActive
                    ? 'bg-primary/10 text-primary'
                    : 'text-muted-foreground hover:bg-accent hover:text-foreground',
                )
              }
            >
              <Shield className="h-4 w-4" />
              <span>Admin & Security</span>
            </NavLink>
          </div>
        )}
      </nav>

      <div className="border-t pt-3 space-y-2">
        <Link
          to="/onboarding"
          className="block text-xs text-primary hover:underline px-2"
        >
          + Create or Join Organization
        </Link>
        <div className="flex items-center justify-between px-2">
          <div className="truncate text-xs">
            <div className="font-medium truncate">{profile?.full_name || 'Member'}</div>
            <div className="text-muted-foreground truncate">{profile?.email}</div>
          </div>
          <Button variant="ghost" size="icon" onClick={handleLogout} title="Sign out">
            <LogOut className="h-4 w-4" />
          </Button>
        </div>
      </div>
    </div>
  )

  return (
    <div className="min-h-screen flex bg-background">
      {/* Desktop Sidebar */}
      <aside className="hidden lg:block w-64 border-r bg-card shrink-0 sticky top-0 h-screen">
        {sidebarContent}
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div className="w-72 bg-card border-r h-full">{sidebarContent}</div>
          <div className="flex-1 bg-black/50" onClick={() => setMobileOpen(false)} />
        </div>
      )}

      <div className="flex-1 flex flex-col min-w-0">
        <header className="sticky top-0 z-30 h-14 border-b bg-card/90 backdrop-blur px-4 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3 flex-1 max-w-xl">
            <Button variant="ghost" size="icon" className="lg:hidden" onClick={() => setMobileOpen(true)}>
              <Menu className="h-5 w-5" />
            </Button>
            <form onSubmit={handleSearch} className="relative flex-1">
              <Search className="h-4 w-4 absolute left-3 top-2.5 text-muted-foreground" />
              <Input
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                placeholder="Search posts, people, communities, events, documents..."
                className="pl-9"
              />
            </form>
          </div>
          <div className="flex items-center gap-2">
            <Link to="/app/network">
              <Button variant="outline" size="sm" className="hidden sm:flex gap-1.5 rounded-full text-xs">
                <QrCode className="h-3.5 w-3.5 text-primary" />
                <span>LAN &amp; QR</span>
              </Button>
            </Link>
            <Button variant="ghost" size="icon" onClick={toggleTheme} aria-label="Toggle theme">
              {theme === 'light' ? <Moon className="h-4 w-4" /> : <Sun className="h-4 w-4" />}
            </Button>
            <Link to="/app/notifications">
              <Button variant="ghost" size="icon" aria-label="Notifications">
                <Bell className="h-4 w-4" />
              </Button>
            </Link>
          </div>
        </header>

        <main className="flex-1 p-4 md:p-6 pb-20 lg:pb-6 max-w-6xl w-full mx-auto">
          <Outlet />
        </main>

        {/* Instagram-Style Mobile Bottom Navigation */}
        <nav className="lg:hidden fixed bottom-0 inset-x-0 z-30 h-14 border-t bg-card/95 backdrop-blur flex items-center justify-around px-2">
          <NavLink to="/app" end className={({ isActive }) => cn('p-2 rounded-lg', isActive ? 'text-primary' : 'text-muted-foreground')}>
            <Home className="h-5 w-5" />
          </NavLink>
          <NavLink to="/app/explore" className={({ isActive }) => cn('p-2 rounded-lg', isActive ? 'text-primary' : 'text-muted-foreground')}>
            <Compass className="h-5 w-5" />
          </NavLink>
          <NavLink to="/app/resources" className={({ isActive }) => cn('p-2 rounded-lg', isActive ? 'text-primary' : 'text-muted-foreground')}>
            <FolderOpen className="h-5 w-5" />
          </NavLink>
          <NavLink to="/app/messages" className={({ isActive }) => cn('p-2 rounded-lg', isActive ? 'text-primary' : 'text-muted-foreground')}>
            <MessageSquare className="h-5 w-5" />
          </NavLink>
          <NavLink to="/app/network" className={({ isActive }) => cn('p-2 rounded-lg', isActive ? 'text-primary' : 'text-muted-foreground')}>
            <QrCode className="h-5 w-5" />
          </NavLink>
        </nav>
      </div>
    </div>
  )
}
