import { useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { QRCodeCanvas } from 'qrcode.react'
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Copy,
  Download,
  KeyRound,
  Lock,
  QrCode,
  RefreshCw,
  Server,
  ShieldAlert,
  ShieldCheck,
  Trash2,
  Unlock,
  UserCheck,
  Users,
  UserX,
  Wifi,
  WifiOff,
} from 'lucide-react'
import { Badge, Button, Card, CardContent, CardHeader, CardTitle, Input } from '@/components/ui/primitives'
import { apiRequest } from '@/services/api'
import { useAppStore } from '@/stores/useAppStore'

interface NetworkStatus {
  host_ip: string | null
  mode?: 'public' | 'lan' | 'offline'
  public_url?: string | null
  join_url?: string | null
  join_token_required?: boolean
  client_ip?: string | null
  access_allowed?: boolean
  access_message?: string | null
  network_lock?: { enabled: boolean; allowed_networks: string[] }
  interfaces: string[]
  frontend_port: number
  backend_port: number
  frontend_url: string | null
  backend_url: string | null
  ws_url: string | null
  network_status: 'connected' | 'limited' | 'disconnected'
  server_status: string
  qr_ready: boolean
  ip_changed: boolean
  lan_only_access: boolean
  allowed_subnets: string[]
  reachability: {
    backend_reachable: boolean
    frontend_reachable: boolean
    remote_clients_seen: number
  }
  client_isolation_warning: string | null
  last_checked_at: string
}

interface NetworkLockStatus {
  enabled: boolean
  allowed_networks: string[]
  locked_at?: string | null
  client_ip: string | null
  suggested_network: string | null
  message?: string
}

interface AdminDashboardData {
  network: NetworkStatus & { approved_subnet?: string | null }
  connected_users_count: number
  total_registered_members: number
  total_registered_devices: number
  active_authorized_devices_count: number
  pending_devices_count: number
  blocked_devices_count: number
  devices: Array<{
    device_id: string
    device_identifier: string
    device_name: string
    device_type: string
    status: 'pending' | 'approved' | 'blocked' | 'revoked'
    last_ip_address: string | null
    last_seen_at: string
    created_at: string | null
    user_id: string
    full_name: string
    username: string
    online: boolean
  }>
  active_sessions: Array<{
    session_id: string
    user_id: string
    full_name: string
    username: string
    email: string
    lan_role: string
    ip_address: string | null
    device_label: string
    status: 'online' | 'idle'
    last_activity: string
  }>
  pending_requests: Array<{
    user_id: string
    full_name: string
    username: string
    email: string
    lan_role: string
    account_status: string
    created_at: string | null
  }>
  members: Array<{
    user_id: string
    full_name: string
    username: string
    email: string
    lan_role: string
    account_status: string
    online: boolean
    last_login_at: string | null
  }>
}

export function NetworkAccessPage() {
  const qc = useQueryClient()
  const qrWrapperRef = useRef<HTMLDivElement>(null)
  const [copied, setCopied] = useState(false)
  const { profile, memberships, activeOrgId } = useAppStore()
  const activeMembership = memberships.find((m) => m.organization_id === activeOrgId)
  const isNetworkAdmin =
    Boolean(profile?.is_platform_super_admin) ||
    profile?.lan_role === 'network_admin' ||
    Boolean(activeMembership?.permissions.includes('org.manage'))

  const { data: netStatus, isFetching } = useQuery({
    queryKey: ['network-status'],
    queryFn: () => apiRequest<NetworkStatus>('/network/status', { skipOrgHeader: true }),
    refetchInterval: 10_000,
  })

  const { data: adminDash } = useQuery({
    queryKey: ['network-admin-dashboard'],
    queryFn: () => apiRequest<AdminDashboardData>('/network/admin/dashboard', { skipOrgHeader: true }),
    enabled: isNetworkAdmin,
    refetchInterval: 8_000,
  })

  const { data: fixerStatus } = useQuery({
    queryKey: ['fixer-status'],
    queryFn: () =>
      apiRequest<{ enabled: boolean; email: string | null }>('/auth/fixer/status', { skipOrgHeader: true }),
    enabled: isNetworkAdmin,
    staleTime: 5 * 60_000,
  })

  const { data: lockStatus } = useQuery({
    queryKey: ['network-lock'],
    queryFn: () => apiRequest<NetworkLockStatus>('/network/lock', { skipOrgHeader: true }),
    enabled: isNetworkAdmin,
    refetchInterval: 15_000,
  })

  const [lockFeedback, setLockFeedback] = useState<{ ok: boolean; message: string } | null>(null)

  const lockEnable = useMutation({
    mutationFn: () =>
      apiRequest<NetworkLockStatus & { message: string }>('/network/lock/enable', {
        method: 'POST',
        skipOrgHeader: true,
      }),
    onSuccess: (res) => {
      setLockFeedback({ ok: true, message: res.message })
      qc.invalidateQueries({ queryKey: ['network-lock'] })
      qc.invalidateQueries({ queryKey: ['network-status'] })
    },
    onError: (err) =>
      setLockFeedback({ ok: false, message: err instanceof Error ? err.message : 'Could not lock the network.' }),
  })

  const lockDisable = useMutation({
    mutationFn: () =>
      apiRequest<NetworkLockStatus & { message: string }>('/network/lock/disable', {
        method: 'POST',
        skipOrgHeader: true,
      }),
    onSuccess: (res) => {
      setLockFeedback({ ok: true, message: res.message })
      qc.invalidateQueries({ queryKey: ['network-lock'] })
      qc.invalidateQueries({ queryKey: ['network-status'] })
    },
    onError: (err) =>
      setLockFeedback({ ok: false, message: err instanceof Error ? err.message : 'Could not unlock the network.' }),
  })

  const refreshMutation = useMutation({
    mutationFn: () => apiRequest<NetworkStatus>('/network/refresh', { method: 'POST', skipOrgHeader: true }),
    onSuccess: (data) => {
      qc.setQueryData(['network-status'], data)
      if (isNetworkAdmin) {
        qc.invalidateQueries({ queryKey: ['network-admin-dashboard'] })
      }
    },
  })

  const memberAction = useMutation({
    mutationFn: async ({ userId, action }: { userId: string; action: 'approve' | 'reject' | 'block' | 'remove' }) => {
      if (action === 'remove') {
        return apiRequest(`/network/admin/members/${userId}`, { method: 'DELETE', skipOrgHeader: true })
      }
      return apiRequest(`/network/admin/members/${userId}/${action}`, { method: 'POST', skipOrgHeader: true })
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['network-admin-dashboard'] }),
  })

  const deviceAction = useMutation({
    mutationFn: async ({ deviceId, action }: { deviceId: string; action: 'approve' | 'reject' | 'block' | 'revoke' }) =>
      apiRequest(`/network/admin/devices/${deviceId}/${action}`, { method: 'POST', skipOrgHeader: true }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['network-admin-dashboard'] }),
  })

  const [resetEmail, setResetEmail] = useState('')
  const [resetNewPassword, setResetNewPassword] = useState('')
  const [resetFeedback, setResetFeedback] = useState<{ ok: boolean; message: string } | null>(null)

  const fixerReset = useMutation({
    mutationFn: (body: { email: string; new_password?: string }) =>
      apiRequest<{ status: string; email: string; sessions_revoked: number; used_default_password: boolean }>(
        '/auth/fixer/reset-password',
        { method: 'POST', skipOrgHeader: true, body: JSON.stringify(body) },
      ),
    onSuccess: (res) => {
      setResetFeedback({
        ok: true,
        message: `Password updated for ${res.email}. ${res.sessions_revoked} active session(s) revoked${
          res.used_default_password ? ' and the account was unlocked' : ''
        }.`,
      })
      setResetNewPassword('')
      qc.invalidateQueries({ queryKey: ['network-admin-dashboard'] })
    },
    onError: (err) => {
      setResetFeedback({ ok: false, message: err instanceof Error ? err.message : 'Password reset failed.' })
    },
  })

  const recoverAdmin = useMutation({
    mutationFn: () =>
      apiRequest<{ status: string; email: string; sessions_revoked: number }>('/auth/fixer/reset-admin', {
        method: 'POST',
        skipOrgHeader: true,
        body: JSON.stringify({}),
      }),
    onSuccess: (res) => {
      setResetFeedback({
        ok: true,
        message: `Administrator ${res.email} restored to the recovery password. ${res.sessions_revoked} session(s) revoked.`,
      })
    },
    onError: (err) => {
      setResetFeedback({ ok: false, message: err instanceof Error ? err.message : 'Admin recovery failed.' })
    },
  })

  const handleCopyLink = async () => {
    const link = netStatus?.join_url || netStatus?.frontend_url
    if (!link) return
    await navigator.clipboard.writeText(link)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }

  const handleDownloadQR = () => {
    const canvas = qrWrapperRef.current?.querySelector('canvas')
    if (!canvas) return
    const url = canvas.toDataURL('image/png')
    const a = document.createElement('a')
    a.href = url
    a.download = `intrasocial-join-qr-${netStatus?.host_ip || 'invite'}.png`
    a.click()
  }

  const isConnected = netStatus?.network_status === 'connected'
  const joinUrl = netStatus?.join_url || netStatus?.frontend_url || null
  const publicHost = (() => {
    const raw = netStatus?.public_url || netStatus?.frontend_url
    if (!raw) return null
    try {
      return new URL(raw).host
    } catch {
      return null
    }
  })()
  const isPublicMode = netStatus?.mode === 'public'
  const connectedAddress = isPublicMode
    ? netStatus?.client_ip || netStatus?.host_ip || publicHost || null
    : netStatus?.host_ip || publicHost || netStatus?.client_ip || null
  const lockOn = Boolean(lockStatus?.enabled || netStatus?.network_lock?.enabled)
  const allowedNetworks = lockStatus?.allowed_networks || netStatus?.network_lock?.allowed_networks || []

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2">
            <QrCode className="h-6 w-6 text-primary" />
            Network Access &amp; Invite Friends
          </h1>
          <p className="text-sm text-muted-foreground">
            Share the join link or QR code. Friends join with a username only — no email, password or admin approval.
          </p>
        </div>
        <Button
          variant="outline"
          onClick={() => refreshMutation.mutate()}
          disabled={refreshMutation.isPending || isFetching}
          className="gap-2"
        >
          <RefreshCw className={`h-4 w-4 ${refreshMutation.isPending || isFetching ? 'animate-spin' : ''}`} />
          Refresh Network
        </Button>
      </div>

      {/* Status Summary Cards */}
      <div className="grid sm:grid-cols-3 gap-4">
        <Card>
          <CardContent className="pt-5 flex items-center gap-3">
            {isConnected ? (
              <Wifi className="h-8 w-8 text-emerald-600 shrink-0" />
            ) : (
              <WifiOff className="h-8 w-8 text-amber-600 shrink-0" />
            )}
            <div className="min-w-0">
              <p className="text-xs text-muted-foreground">
                {isPublicMode ? 'Public IP of your network (seen by the server)' : 'Host LAN / Hotspot IP'}
              </p>
              <p className="text-lg font-bold font-mono truncate">{connectedAddress || 'Not detected'}</p>
              {isPublicMode && (
                <p className="text-xs text-muted-foreground leading-snug">
                  Your ipconfig address (e.g. 10.65.238.160) is private. The cloud server can only see this
                  public IP, and every device on the same Wi-Fi shares it.
                </p>
              )}
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="pt-5 flex items-center gap-3">
            <Server className="h-8 w-8 text-primary shrink-0" />
            <div>
              <p className="text-xs text-muted-foreground">Network &amp; Server Status</p>
              <div className="flex items-center gap-2 mt-0.5">
                <Badge variant={isConnected ? 'default' : 'outline'}>
                  {netStatus?.network_status || 'checking'}
                </Badge>
                <Badge variant="secondary">{netStatus?.server_status || 'running'}</Badge>
              </div>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="pt-5 flex items-center gap-3">
            <ShieldCheck className="h-8 w-8 text-emerald-600 shrink-0" />
            <div>
              <p className="text-xs text-muted-foreground">Private Access Control</p>
              <p className="text-sm font-semibold">
                {netStatus?.lan_only_access ? 'Private LAN Only (Public Denied)' : 'Custom Subnet Policy'}
              </p>
              <p className="text-xs text-muted-foreground">
                Remote clients seen: {netStatus?.reachability.remote_clients_seen ?? 0}
              </p>
            </div>
          </CardContent>
        </Card>
      </div>

      {netStatus?.client_isolation_warning && (
        <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-4 text-sm flex gap-3">
          <AlertTriangle className="h-5 w-5 text-amber-600 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <p className="font-semibold text-amber-900 dark:text-amber-200">Reachability &amp; Hotspot Advisory</p>
            <p className="text-xs text-muted-foreground">{netStatus.client_isolation_warning}</p>
          </div>
        </div>
      )}

      {isNetworkAdmin && (
        <Card className={lockOn ? 'border-emerald-500/40' : 'border-amber-500/40'}>
          <CardHeader>
            <CardTitle className="text-base flex flex-wrap items-center gap-2">
              {lockOn ? (
                <Lock className="h-5 w-5 text-emerald-600" />
              ) : (
                <Unlock className="h-5 w-5 text-amber-600" />
              )}
              Strict Network Lock
              <Badge variant={lockOn ? 'default' : 'outline'}>{lockOn ? 'ON' : 'OFF'}</Badge>
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <p className="text-sm text-muted-foreground">
              When ON, only devices using the public IP seen by the platform can open it. Devices on the same
              hotspot usually share this public IP; the cloud site cannot see their different private Wi-Fi IPs.
              Everyone connecting from another public IP is blocked, even if they know the link.
            </p>
            <div className="grid sm:grid-cols-2 gap-3">
              <div className="rounded-lg bg-muted p-3 min-w-0">
                <p className="text-xs text-muted-foreground">Current public IP seen by the platform</p>
                <p className="font-mono font-semibold truncate">
                  {lockStatus?.client_ip || netStatus?.client_ip || 'Detecting...'}
                </p>
              </div>
              <div className="rounded-lg bg-muted p-3 min-w-0">
                <p className="text-xs text-muted-foreground">Allowed network(s)</p>
                <p className="font-mono text-sm break-all">
                  {allowedNetworks.length ? allowedNetworks.join(', ') : 'Not locked yet'}
                </p>
              </div>
            </div>

            {lockOn && netStatus?.access_allowed === false && (
              <div className="rounded-lg bg-destructive/10 text-destructive p-3 text-sm">
                Your current IP is not allowed. Open the login page and use the recovery admin account to
                unlock the network.
              </div>
            )}
            {lockFeedback && (
              <div
                className={`rounded-lg p-3 text-sm ${
                  lockFeedback.ok
                    ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
                    : 'bg-destructive/10 text-destructive'
                }`}
              >
                {lockFeedback.message}
              </div>
            )}

            <div className="flex flex-wrap gap-2">
              {!lockOn ? (
                <Button
                  onClick={() => lockEnable.mutate()}
                  disabled={lockEnable.isPending}
                  className="gap-2"
                >
                  <Lock className="h-4 w-4" />
                  {lockEnable.isPending ? 'Locking...' : 'Lock to my current IP'}
                </Button>
              ) : (
                <Button
                  onClick={() => lockDisable.mutate()}
                  disabled={lockDisable.isPending}
                  variant="outline"
                  className="gap-2"
                >
                  <Unlock className="h-4 w-4" />
                  {lockDisable.isPending ? 'Unlocking...' : 'Unlock network'}
                </Button>
              )}
            </div>
            <p className="text-xs text-muted-foreground">
              Click “Lock to my current IP” while this laptop is connected to the hotspot. This allows the
              hotspot's public IP, not the laptop's private Wi-Fi address. If the public IP changes, use the
              recovery admin account to unlock and lock again.
            </p>
          </CardContent>
        </Card>
      )}

      {/* QR Code & Instructions */}
      <div className="grid lg:grid-cols-2 gap-6">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Scan to Open IntraSocial on This Hotspot</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col items-center gap-4">
            {netStatus?.qr_ready && joinUrl ? (
              <>
                <div ref={qrWrapperRef} className="p-4 rounded-xl bg-white border shadow-sm">
                  <QRCodeCanvas value={joinUrl} size={220} level="M" includeMargin />
                </div>
                <div className="text-center space-y-1">
                  <p className="text-xs text-muted-foreground">Community Join Link (username only)</p>
                  <p className="font-mono text-sm font-semibold text-primary break-all">{joinUrl}</p>
                  {netStatus?.join_token_required && (
                    <p className="text-xs text-muted-foreground">Invite token required — share this exact link.</p>
                  )}
                </div>
                <div className="flex flex-wrap justify-center gap-2 w-full">
                  <Button onClick={handleDownloadQR} variant="outline" className="gap-2">
                    <Download className="h-4 w-4" />
                    Download QR Code
                  </Button>
                  <Button onClick={handleCopyLink} className="gap-2">
                    {copied ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}
                    {copied ? 'Copied!' : 'Copy Join Link'}
                  </Button>
                </div>
              </>
            ) : (
              <div className="py-10 text-center space-y-2 text-muted-foreground">
                <WifiOff className="h-10 w-10 mx-auto text-amber-600" />
                <p className="font-medium text-foreground">Join link unavailable</p>
                <p className="text-xs max-w-sm">
                  Connect this host to a mobile hotspot or Wi-Fi network and click Refresh Network. In the
                  cloud the public site URL is used automatically.
                </p>
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-base">How Friends Connect via Mobile Hotspot</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-sm">
            <ol className="list-decimal list-inside space-y-2 text-muted-foreground">
              <li>Turn on a mobile hotspot on your phone (or connect everyone to the same private Wi-Fi router).</li>
              <li>Connect this host laptop to that hotspot and click <strong className="text-foreground">Refresh Network</strong> if the IP changes.</li>
              <li>Have friends connect their phones or laptops to the <strong className="text-foreground">same hotspot</strong>.</li>
              <li>Friends scan the QR code (or open the copied join link) on their phone or laptop.</li>
              <li>Friends choose a username and are signed in immediately — no verification or approval step.</li>
            </ol>
            <div className="rounded-md bg-muted p-3 text-xs space-y-1">
              <p className="font-semibold">How it works</p>
              <p className="text-muted-foreground">
                The QR code opens the <strong className="text-foreground">/join</strong> page. A returning member
                can enter the same username to sign back in. Nothing else is required.
              </p>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Connected Users, Devices & Membership Admin Dashboard */}
      {isNetworkAdmin && adminDash && (
        <div className="space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-xl font-bold tracking-tight flex items-center gap-2">
              <Users className="h-5 w-5 text-primary" />
              Live Network Dashboard &amp; Device Authorization
            </h2>
            <div className="flex flex-wrap gap-2">
              {adminDash.network.approved_subnet && (
                <Badge variant="outline">Subnet: {adminDash.network.approved_subnet}</Badge>
              )}
              <Badge variant="default">{adminDash.connected_users_count} Online Now</Badge>
            </div>
          </div>

          {/* V2 Live Summary Counters */}
          <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
            <Card>
              <CardContent className="pt-4">
                <p className="text-xs text-muted-foreground">Online Members</p>
                <p className="text-2xl font-bold">{adminDash.connected_users_count}</p>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="pt-4">
                <p className="text-xs text-muted-foreground">Total Members</p>
                <p className="text-2xl font-bold">{adminDash.total_registered_members}</p>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="pt-4">
                <p className="text-xs text-muted-foreground">Active Devices</p>
                <p className="text-2xl font-bold">{adminDash.active_authorized_devices_count}</p>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="pt-4">
                <p className="text-xs text-muted-foreground">Pending Devices</p>
                <p className="text-2xl font-bold text-amber-600">{adminDash.pending_devices_count}</p>
              </CardContent>
            </Card>
            <Card>
              <CardContent className="pt-4">
                <p className="text-xs text-muted-foreground">Blocked / Revoked</p>
                <p className="text-2xl font-bold text-destructive">{adminDash.blocked_devices_count}</p>
              </CardContent>
            </Card>
          </div>

          {/* Registered Devices Table */}
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Registered Devices ({adminDash.total_registered_devices})</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              {adminDash.devices.length === 0 ? (
                <p className="text-sm text-muted-foreground">No devices registered yet.</p>
              ) : (
                adminDash.devices.map((d) => (
                  <div key={d.device_id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3 text-sm">
                    <div className="space-y-0.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className={`h-2.5 w-2.5 rounded-full ${d.online ? 'bg-emerald-500' : 'bg-muted-foreground/40'}`} />
                        <span className="font-medium">{d.device_name}</span>
                        <Badge variant="outline" className="text-[11px]">{d.device_type}</Badge>
                        <Badge variant={d.status === 'approved' ? 'default' : d.status === 'pending' ? 'secondary' : 'destructive'}>
                          {d.status}
                        </Badge>
                      </div>
                      <p className="text-xs text-muted-foreground">
                        Owner: {d.full_name} (@{d.username}) · IP: {d.last_ip_address || 'unknown'} · Last seen: {new Date(d.last_seen_at).toLocaleTimeString()}
                      </p>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {d.status !== 'approved' && (
                        <Button size="sm" onClick={() => deviceAction.mutate({ deviceId: d.device_id, action: 'approve' })}>
                          Approve
                        </Button>
                      )}
                      {d.status === 'pending' && (
                        <Button size="sm" variant="outline" onClick={() => deviceAction.mutate({ deviceId: d.device_id, action: 'reject' })}>
                          Reject
                        </Button>
                      )}
                      {d.status !== 'blocked' && (
                        <Button size="sm" variant="destructive" onClick={() => deviceAction.mutate({ deviceId: d.device_id, action: 'block' })}>
                          Block
                        </Button>
                      )}
                      {d.status === 'approved' && (
                        <Button size="sm" variant="outline" onClick={() => deviceAction.mutate({ deviceId: d.device_id, action: 'revoke' })}>
                          Revoke
                        </Button>
                      )}
                    </div>
                  </div>
                ))
              )}
            </CardContent>
          </Card>

          {/* Pending Requests */}
          <Card>
            <CardHeader>
              <CardTitle className="text-base flex items-center gap-2">
                <ShieldAlert className="h-4 w-4 text-amber-600" />
                Pending Membership Requests ({adminDash.pending_requests.length})
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              {adminDash.pending_requests.length === 0 ? (
                <p className="text-sm text-muted-foreground">No pending membership requests.</p>
              ) : (
                adminDash.pending_requests.map((u) => (
                  <div key={u.user_id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3">
                    <div>
                      <p className="font-medium text-sm">{u.full_name} <span className="text-muted-foreground">(@{u.username})</span></p>
                      <p className="text-xs text-muted-foreground">{u.email}</p>
                    </div>
                    <div className="flex gap-2">
                      <Button
                        size="sm"
                        onClick={() => memberAction.mutate({ userId: u.user_id, action: 'approve' })}
                        className="gap-1"
                      >
                        <UserCheck className="h-3.5 w-3.5" /> Approve
                      </Button>
                      <Button
                        size="sm"
                        variant="destructive"
                        onClick={() => memberAction.mutate({ userId: u.user_id, action: 'reject' })}
                        className="gap-1"
                      >
                        <UserX className="h-3.5 w-3.5" /> Reject
                      </Button>
                    </div>
                  </div>
                ))
              )}
            </CardContent>
          </Card>

          {/* Active Sessions */}
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Active Authenticated Sessions ({adminDash.active_sessions.length})</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              {adminDash.active_sessions.length === 0 ? (
                <p className="text-sm text-muted-foreground">No active sessions recorded yet.</p>
              ) : (
                adminDash.active_sessions.map((s) => (
                  <div key={s.session_id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3 text-sm">
                    <div className="space-y-0.5">
                      <div className="flex items-center gap-2">
                        <span className={`h-2.5 w-2.5 rounded-full ${s.status === 'online' ? 'bg-emerald-500' : 'bg-amber-400'}`} />
                        <span className="font-medium">{s.full_name}</span>
                        <span className="text-xs text-muted-foreground">@{s.username}</span>
                        <Badge variant="outline">{s.lan_role}</Badge>
                      </div>
                      <p className="text-xs text-muted-foreground">
                        IP: {s.ip_address || 'unknown'} · {s.device_label || 'Browser'}
                      </p>
                    </div>
                    <div className="text-right text-xs text-muted-foreground">
                      <p className="font-medium text-foreground capitalize">{s.status}</p>
                      <p>Last activity: {new Date(s.last_activity).toLocaleTimeString()}</p>
                    </div>
                  </div>
                ))
              )}
            </CardContent>
          </Card>

          {/* Administrator recovery (reserved fixer account) */}
          {fixerStatus?.enabled && (
            <Card>
              <CardHeader>
                <CardTitle className="text-base flex items-center gap-2">
                  <KeyRound className="h-4 w-4" /> Administrator recovery
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                <p className="text-xs text-muted-foreground">
                  Reserved recovery account{' '}
                  <span className="font-mono text-foreground">{fixerStatus.email}</span> can reset any member
                  password or restore a locked-out administrator. A reset revokes the account&apos;s active
                  sessions and unlocks blocked or pending accounts.
                </p>
                <div className="grid gap-2 sm:grid-cols-2">
                  <Input
                    type="email"
                    placeholder="member@organization.edu"
                    value={resetEmail}
                    onChange={(e) => setResetEmail(e.target.value)}
                  />
                  <Input
                    type="password"
                    placeholder="New password (optional — uses recovery password)"
                    value={resetNewPassword}
                    onChange={(e) => setResetNewPassword(e.target.value)}
                  />
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button
                    size="sm"
                    disabled={fixerReset.isPending || resetEmail.trim().length < 4}
                    onClick={() => {
                      setResetFeedback(null)
                      fixerReset.mutate({
                        email: resetEmail.trim(),
                        new_password: resetNewPassword ? resetNewPassword : undefined,
                      })
                    }}
                  >
                    {fixerReset.isPending ? 'Resetting...' : 'Reset password'}
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={recoverAdmin.isPending}
                    onClick={() => {
                      setResetFeedback(null)
                      recoverAdmin.mutate()
                    }}
                  >
                    <ShieldCheck className="h-3.5 w-3.5" /> Restore primary admin
                  </Button>
                </div>
                {resetFeedback && (
                  <p className={`text-xs ${resetFeedback.ok ? 'text-emerald-600' : 'text-destructive'}`}>
                    {resetFeedback.message}
                  </p>
                )}
              </CardContent>
            </Card>
          )}

          {/* All Members Management */}
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Network Members ({adminDash.members.length})</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              {adminDash.members.map((m) => (
                <div key={m.user_id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3 text-sm">
                  <div className="flex items-center gap-2.5">
                    {m.online ? (
                      <CheckCircle2 className="h-4 w-4 text-emerald-600 shrink-0" />
                    ) : (
                      <div className="h-3 w-3 rounded-full bg-muted-foreground/40 shrink-0" />
                    )}
                    <div>
                      <p className="font-medium">
                        {m.full_name} <span className="text-xs text-muted-foreground">({m.email})</span>
                      </p>
                      <div className="flex gap-1.5 mt-0.5">
                        <Badge variant="secondary">{m.lan_role}</Badge>
                        <Badge variant="outline">{m.account_status}</Badge>
                      </div>
                    </div>
                  </div>
                  {m.user_id !== profile?.id &&
                    m.email?.toLowerCase() !== fixerStatus?.email?.toLowerCase() && (
                    <div className="flex gap-2">
                      {m.account_status !== 'blocked' && (
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => memberAction.mutate({ userId: m.user_id, action: 'block' })}
                        >
                          Block
                        </Button>
                      )}
                      {m.account_status === 'blocked' && (
                        <Button
                          size="sm"
                          onClick={() => memberAction.mutate({ userId: m.user_id, action: 'approve' })}
                        >
                          Unblock
                        </Button>
                      )}
                      <Button
                        size="sm"
                        variant="destructive"
                        onClick={() => memberAction.mutate({ userId: m.user_id, action: 'remove' })}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    </div>
                  )}
                </div>
              ))}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  )
}
