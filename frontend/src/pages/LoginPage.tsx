import { useEffect, useState } from 'react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { AlertTriangle, Building2 } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { Button, Card, CardContent, CardHeader, CardTitle, Input } from '@/components/ui/primitives'
import { isSupabaseConfigured, supabase } from '@/lib/supabase'
import { apiRequest } from '@/services/api'
import { useAppStore } from '@/stores/useAppStore'
import type { MembershipSummary, UserProfile } from '@/types'

const loginSchema = z.object({
  email: z.string().email('Enter a valid organizational email'),
  password: z.string().min(6, 'Password must be at least 6 characters'),
})

type LoginForm = z.infer<typeof loginSchema>

export function LoginPage() {
  const [error, setError] = useState<string | null>(null)
  const [resetSent, setResetSent] = useState(false)
  const [authMode, setAuthMode] = useState<'local' | 'supabase'>('local')
  const [fixer, setFixer] = useState<{ enabled: boolean; email: string | null } | null>(null)
  const navigate = useNavigate()
  const { setSession, setMe } = useAppStore()

  useEffect(() => {
    let cancelled = false
    apiRequest<{ enabled: boolean; email: string | null }>('/auth/fixer/status', { skipOrgHeader: true })
      .then((res) => {
        if (!cancelled) setFixer(res)
      })
      .catch(() => {
        /* Recovery metadata is optional; ignore failures. */
      })
    return () => {
      cancelled = true
    }
  }, [])

  const {
    register,
    handleSubmit,
    getValues,
    setValue,
    formState: { errors, isSubmitting },
  } = useForm<LoginForm>({ resolver: zodResolver(loginSchema) })

  const onSubmit = async (values: LoginForm) => {
    setError(null)
    try {
      if (authMode === 'supabase') {
        if (!supabase) {
          setError('Supabase Auth is not configured. Use Local LAN Sign-In instead.')
          return
        }
        const { data, error: authErr } = await supabase.auth.signInWithPassword({
          email: values.email,
          password: values.password,
        })
        if (authErr || !data.session) {
          setError(authErr?.message || 'Unable to sign in.')
          return
        }
        setSession(data.session.access_token)
      } else {
        const res = await apiRequest<{ access_token: string | null }>('/auth/local/login', {
          method: 'POST',
          skipOrgHeader: true,
          body: JSON.stringify({
            email: values.email,
            password: values.password,
            device_label: navigator.userAgent.includes('Mobile') ? 'Mobile Browser' : 'Desktop Browser',
          }),
        })
        if (!res.access_token) {
          setError('Unable to sign in.')
          return
        }
        setSession(res.access_token)
      }

      // /auth/me can transiently fail right after login (for example when the
      // request lands on a fresh serverless instance). Retry briefly instead of
      // showing a scary error even though authentication succeeded.
      let me: { profile: UserProfile; memberships: MembershipSummary[] } | null = null
      for (let attempt = 0; attempt < 3; attempt++) {
        try {
          me = await apiRequest<{ profile: UserProfile; memberships: MembershipSummary[] }>('/auth/me', {
            skipOrgHeader: true,
          })
          break
        } catch (err) {
          if (attempt === 2) throw err
          await new Promise((resolve) => setTimeout(resolve, 400))
        }
      }
      if (!me) {
        navigate('/app')
        return
      }
      setMe(me.profile, me.memberships)
      if (me.memberships.length === 0) {
        navigate('/onboarding')
      } else {
        navigate('/app')
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to sign in.')
    }
  }

  const handlePasswordReset = async () => {
    setError(null)
    const email = getValues('email')
    if (authMode === 'local' || !supabase) {
      setError(
        'Local passwords are reset by an administrator. Sign in as the recovery administrator (see Administrator recovery below) and open Network & QR → Administrator recovery.',
      )
      return
    }
    if (!email) {
      setError('Enter your email above to request a password reset.')
      return
    }
    const { error: resetErr } = await supabase.auth.resetPasswordForEmail(email)
    if (resetErr) {
      setError(resetErr.message)
      return
    }
    setResetSent(true)
  }

  return (
    <div className="min-h-screen flex items-center justify-center p-4 bg-muted/30">
      <Card className="w-full max-w-md">
        <CardHeader className="text-center">
          <div className="mx-auto h-10 w-10 rounded-lg bg-primary text-primary-foreground flex items-center justify-center mb-2">
            <Building2 className="h-5 w-5" />
          </div>
          <CardTitle className="text-2xl">Sign in to IntraSocial</CardTitle>
          <p className="text-sm text-muted-foreground">Access your private organizational workspace</p>
        </CardHeader>
        <CardContent className="space-y-4">
          {isSupabaseConfigured && (
            <div className="grid grid-cols-2 gap-1 rounded-lg bg-muted p-1 text-xs">
              <button
                type="button"
                onClick={() => setAuthMode('local')}
                className={`rounded-md py-1.5 font-medium transition-colors ${authMode === 'local' ? 'bg-background shadow-sm' : 'text-muted-foreground'}`}
              >
                Local LAN Account
              </button>
              <button
                type="button"
                onClick={() => setAuthMode('supabase')}
                className={`rounded-md py-1.5 font-medium transition-colors ${authMode === 'supabase' ? 'bg-background shadow-sm' : 'text-muted-foreground'}`}
              >
                Supabase Cloud
              </button>
            </div>
          )}
          {authMode === 'supabase' && !isSupabaseConfigured && (
            <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-xs flex gap-2">
              <AlertTriangle className="h-4 w-4 text-amber-600 shrink-0 mt-0.5" />
              <span>
                Supabase Auth environment variables are unconfigured. Switch to Local LAN Account.
              </span>
            </div>
          )}
          {error && <div className="rounded-lg bg-destructive/10 text-destructive p-3 text-sm">{error}</div>}
          {resetSent && <div className="rounded-lg bg-primary/10 text-primary p-3 text-sm">Password reset link sent to your email.</div>}

          <form onSubmit={handleSubmit(onSubmit)} className="space-y-3">
            <div className="space-y-1">
              <label className="text-sm font-medium">Email</label>
              <Input type="email" placeholder="you@organization.edu" {...register('email')} />
              {errors.email && <p className="text-xs text-destructive">{errors.email.message}</p>}
            </div>
            <div className="space-y-1">
              <label className="text-sm font-medium">Password</label>
              <Input type="password" placeholder="••••••••" {...register('password')} />
              {errors.password && <p className="text-xs text-destructive">{errors.password.message}</p>}
            </div>
            <Button type="submit" className="w-full" disabled={isSubmitting}>
              {isSubmitting ? 'Signing in...' : 'Sign In'}
            </Button>
          </form>

          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <button type="button" onClick={handlePasswordReset} className="hover:underline">
              Forgot password?
            </button>
            <Link to="/register" className="text-primary hover:underline font-medium">
              Create an account
            </Link>
          </div>

          {fixer?.enabled && fixer.email && (
            <div className="rounded-lg border border-dashed p-3 text-xs space-y-1.5">
              <p className="font-medium text-foreground">Administrator recovery</p>
              <p className="text-muted-foreground">
                Reserved recovery account:{' '}
                <span className="font-mono text-foreground">{fixer.email}</span>. Sign in with it, then open{' '}
                <strong className="text-foreground">Network &amp; QR → Administrator recovery</strong> to reset a
                member password or restore a locked-out admin.
              </p>
              <button
                type="button"
                className="text-primary hover:underline font-medium"
                onClick={() => setValue('email', fixer.email ?? '')}
              >
                Use recovery email
              </button>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
