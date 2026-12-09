import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { UserRound, Zap } from 'lucide-react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { Button, Card, CardContent, CardHeader, CardTitle, Input } from '@/components/ui/primitives'
import { apiRequest } from '@/services/api'
import { useAppStore } from '@/stores/useAppStore'

const joinSchema = z.object({
  username: z
    .string()
    .min(3, 'Username must be at least 3 characters')
    .max(32, 'Username must be 32 characters or fewer')
    .regex(/^[a-zA-Z0-9][a-zA-Z0-9_.-]*$/, 'Use letters, numbers, dots, dashes or underscores'),
})

type JoinForm = z.infer<typeof joinSchema>

export function RegisterPage() {
  const [error, setError] = useState<string | null>(null)
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()
  const { setSession } = useAppStore()
  const inviteToken = searchParams.get('invite') || undefined

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<JoinForm>({ resolver: zodResolver(joinSchema) })

  const onSubmit = async (values: JoinForm) => {
    setError(null)
    try {
      const res = await apiRequest<{
        access_token: string | null
        status: string
        message: string
      }>('/auth/quick-join', {
        method: 'POST',
        skipOrgHeader: true,
        body: JSON.stringify({
          username: values.username,
          invite_token: inviteToken,
          device_label: 'Community Join',
        }),
      })
      if (!res.access_token) {
        setError(res.message || 'Could not join the community. Please try another username.')
        return
      }
      setSession(res.access_token)
      navigate('/app')
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not join the community.')
    }
  }

  return (
    <div className="min-h-screen flex items-center justify-center p-4 bg-muted/30">
      <Card className="w-full max-w-md">
        <CardHeader className="text-center">
          <div className="mx-auto h-10 w-10 rounded-lg bg-primary text-primary-foreground flex items-center justify-center mb-2">
            <Zap className="h-5 w-5" />
          </div>
          <CardTitle className="text-2xl">Join the community</CardTitle>
          <p className="text-sm text-muted-foreground">
            Pick a username. No email, password or approval required.
          </p>
        </CardHeader>
        <CardContent className="space-y-4">
          {error && <div className="rounded-lg bg-destructive/10 text-destructive p-3 text-sm">{error}</div>}

          <form onSubmit={handleSubmit(onSubmit)} className="space-y-3">
            <div className="space-y-1">
              <label className="text-sm font-medium">Username</label>
              <div className="relative">
                <UserRound className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
                <Input
                  className="pl-9"
                  placeholder="priya.sharma"
                  autoComplete="username"
                  autoFocus
                  {...register('username')}
                />
              </div>
              {errors.username && <p className="text-xs text-destructive">{errors.username.message}</p>}
              <p className="text-xs text-muted-foreground">
                Already joined before? Enter the same username to sign back in.
              </p>
            </div>
            <Button type="submit" className="w-full" disabled={isSubmitting}>
              {isSubmitting ? 'Joining...' : 'Join Community'}
            </Button>
          </form>

          <p className="text-center text-xs text-muted-foreground">
            Have an email account?{' '}
            <Link to="/login" className="text-primary hover:underline font-medium">
              Sign In
            </Link>
          </p>
        </CardContent>
      </Card>
    </div>
  )
}
