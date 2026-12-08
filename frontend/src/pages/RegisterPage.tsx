import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { AlertTriangle, Building2 } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { Button, Card, CardContent, CardHeader, CardTitle, Input } from '@/components/ui/primitives'
import { isSupabaseConfigured, supabase } from '@/lib/supabase'
import { apiRequest } from '@/services/api'
import { useAppStore } from '@/stores/useAppStore'

const registerSchema = z.object({
  fullName: z.string().min(2, 'Full name is required'),
  email: z.string().email('Valid email is required'),
  password: z.string().min(8, 'Password must be at least 8 characters'),
})

type RegisterForm = z.infer<typeof registerSchema>

export function RegisterPage() {
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [authMode, setAuthMode] = useState<'local' | 'supabase'>('local')
  const navigate = useNavigate()
  const { setSession } = useAppStore()

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<RegisterForm>({ resolver: zodResolver(registerSchema) })

  const onSubmit = async (values: RegisterForm) => {
    setError(null)
    setNotice(null)
    if (authMode === 'supabase') {
      if (!supabase) {
        setError('Supabase Auth is not configured. Use Local LAN Registration instead.')
        return
      }
      const { data, error: signUpErr } = await supabase.auth.signUp({
        email: values.email,
        password: values.password,
        options: {
          data: { full_name: values.fullName },
        },
      })
      if (signUpErr) {
        setError(signUpErr.message)
        return
      }
      if (data.session) {
        setSession(data.session.access_token)
        navigate('/onboarding')
      } else {
        setNotice('Verification email sent! Please verify your email address, then sign in.')
      }
      return
    }

    try {
      const res = await apiRequest<{ access_token: string | null; status: string; message: string }>('/auth/local/register', {
        method: 'POST',
        skipOrgHeader: true,
        body: JSON.stringify({
          full_name: values.fullName,
          email: values.email,
          password: values.password,
        }),
      })
      if (res.access_token) {
        setSession(res.access_token)
        navigate('/onboarding')
      } else {
        setNotice(res.message || 'Registration submitted! Wait for the Network Administrator to approve your account.')
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Registration failed.')
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center p-4 bg-muted/30">
      <Card className="w-full max-w-md">
        <CardHeader className="text-center">
          <div className="mx-auto h-10 w-10 rounded-lg bg-primary text-primary-foreground flex items-center justify-center mb-2">
            <Building2 className="h-5 w-5" />
          </div>
          <CardTitle className="text-2xl">Create your account</CardTitle>
          <p className="text-sm text-muted-foreground">Join or register an IntraSocial organization</p>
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
              <span>Supabase Auth is unconfigured. Use Local LAN Account.</span>
            </div>
          )}
          {error && <div className="rounded-lg bg-destructive/10 text-destructive p-3 text-sm">{error}</div>}
          {notice && <div className="rounded-lg bg-primary/10 text-primary p-3 text-sm">{notice}</div>}

          <form onSubmit={handleSubmit(onSubmit)} className="space-y-3">
            <div className="space-y-1">
              <label className="text-sm font-medium">Full Name</label>
              <Input placeholder="Dr. Priya Sharma" {...register('fullName')} />
              {errors.fullName && <p className="text-xs text-destructive">{errors.fullName.message}</p>}
            </div>
            <div className="space-y-1">
              <label className="text-sm font-medium">Work / Campus Email</label>
              <Input type="email" placeholder="priya@university.edu" {...register('email')} />
              {errors.email && <p className="text-xs text-destructive">{errors.email.message}</p>}
            </div>
            <div className="space-y-1">
              <label className="text-sm font-medium">Password</label>
              <Input type="password" placeholder="At least 8 characters" {...register('password')} />
              {errors.password && <p className="text-xs text-destructive">{errors.password.message}</p>}
            </div>
            <Button type="submit" className="w-full" disabled={isSubmitting}>
              {isSubmitting ? 'Creating account...' : 'Register'}
            </Button>
          </form>

          <p className="text-center text-xs text-muted-foreground">
            Already have an account?{' '}
            <Link to="/login" className="text-primary hover:underline font-medium">
              Sign In
            </Link>
          </p>
        </CardContent>
      </Card>
    </div>
  )
}
