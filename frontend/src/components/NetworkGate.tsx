import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Lock, WifiOff } from 'lucide-react'
import { Link, useLocation } from 'react-router-dom'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/primitives'
import { apiRequest } from '@/services/api'
import { useAppStore } from '@/stores/useAppStore'

interface GateStatus {
  access_allowed?: boolean
  access_message?: string | null
  client_ip?: string | null
  network_lock?: { enabled: boolean; allowed_networks: string[] }
}

/**
 * Blocks the whole app when the administrator has pinned access to a network
 * and this device is not on it. The login page and a recovery unlock action
 * stay reachable so the reserved administrator can recover after an IP change.
 */
export function NetworkGate({ children }: { children: React.ReactNode }) {
  const location = useLocation()
  const qc = useQueryClient()
  const accessToken = useAppStore((s) => s.accessToken)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState<string | null>(null)

  const { data, isLoading, isError } = useQuery({
    queryKey: ['network-status'],
    queryFn: () => apiRequest<GateStatus>('/network/status', { skipOrgHeader: true }),
    refetchInterval: 15_000,
    staleTime: 10_000,
    retry: false,
  })

  const onRecoveryPage = location.pathname === '/login'
  const blocked = data?.access_allowed === false && !onRecoveryPage

  const unlockNetwork = async () => {
    setBusy(true)
    setMessage(null)
    try {
      await apiRequest('/network/lock/disable', { method: 'POST', skipOrgHeader: true })
      await qc.invalidateQueries({ queryKey: ['network-status'] })
      await qc.invalidateQueries({ queryKey: ['network-lock'] })
    } catch (err) {
      setMessage(
        err instanceof Error
          ? err.message
          : 'Unlock failed. Sign in with the recovery administrator account and try again.',
      )
    } finally {
      setBusy(false)
    }
  }

  if (isLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-muted/30">
        <div className="flex items-center gap-2 text-sm text-muted-foreground">
          <span className="h-4 w-4 rounded-full border-2 border-primary border-t-transparent animate-spin" />
          Checking network access...
        </div>
      </div>
    )
  }

  if (isError || !blocked) {
    return <>{children}</>
  }

  return (
    <div className="min-h-screen flex items-center justify-center p-4 bg-muted/30">
      <Card className="w-full max-w-md border-destructive/40">
        <CardHeader className="text-center">
          <div className="mx-auto h-12 w-12 rounded-full bg-destructive/10 text-destructive flex items-center justify-center mb-2">
            <Lock className="h-6 w-6" />
          </div>
          <CardTitle className="text-2xl">Network locked</CardTitle>
          <p className="text-sm text-muted-foreground">
            This device is not connected to the host's network.
          </p>
        </CardHeader>
        <CardContent className="space-y-4 text-sm">
          <div className="rounded-lg bg-muted p-3 space-y-1">
            <p className="text-xs text-muted-foreground">Your current public IP</p>
            <p className="font-mono font-semibold break-all">{data?.client_ip || 'Unknown'}</p>
            <p className="text-xs text-muted-foreground pt-1">Allowed network</p>
            <p className="font-mono text-xs break-all">
              {data?.network_lock?.allowed_networks?.length
                ? data.network_lock.allowed_networks.join(', ')
                : 'Contact the host to allow this device.'}
            </p>
          </div>
          <p className="text-muted-foreground flex gap-2">
            <WifiOff className="h-4 w-4 shrink-0 mt-0.5" />
            Connect this device to the host's Wi-Fi/hotspot, then refresh the page.
          </p>

          {message && <div className="rounded-lg bg-destructive/10 text-destructive p-3">{message}</div>}

          {accessToken ? (
            <button
              type="button"
              onClick={unlockNetwork}
              disabled={busy}
              className="inline-flex w-full items-center justify-center gap-2 rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:bg-primary/90 disabled:opacity-50"
            >
              {busy ? 'Unlocking...' : 'Unlock network (recovery admin)'}
            </button>
          ) : (
            <Link
              to="/login"
              className="inline-flex w-full items-center justify-center gap-2 rounded-md bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:bg-primary/90"
            >
              Recovery login
            </Link>
          )}
          <p className="text-xs text-muted-foreground">
            Unlocking requires the reserved recovery administrator account. After unlocking, open the Network
            page and lock again from the correct Wi-Fi.
          </p>
        </CardContent>
      </Card>
    </div>
  )
}
