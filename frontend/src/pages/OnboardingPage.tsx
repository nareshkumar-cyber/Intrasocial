import { useState } from 'react'
import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { z } from 'zod'
import { Building2, KeyRound } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { Button, Card, CardContent, CardHeader, CardTitle, Input, Textarea } from '@/components/ui/primitives'
import { apiRequest } from '@/services/api'
import { useAppStore } from '@/stores/useAppStore'
import type { MembershipSummary, Organization, UserProfile } from '@/types'

const createOrgSchema = z.object({
  name: z.string().min(2, 'Organization name is required'),
  slug: z.string().min(2).regex(/^[a-z0-9-]+$/, 'Lowercase letters, numbers, and hyphens only'),
  org_type: z.enum(['university', 'college', 'company', 'institute', 'community', 'private']),
  description: z.string().optional(),
})

type CreateOrgForm = z.infer<typeof createOrgSchema>

export function OnboardingPage() {
  const [inviteToken, setInviteToken] = useState('')
  const [error, setError] = useState<string | null>(null)
  const navigate = useNavigate()
  const { setMe, setActiveOrgId } = useAppStore()

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<CreateOrgForm>({
    resolver: zodResolver(createOrgSchema),
    defaultValues: { org_type: 'company' },
  })

  const refreshAndEnter = async (orgId?: string) => {
    const me = await apiRequest<{ profile: UserProfile; memberships: MembershipSummary[] }>('/auth/me', {
      skipOrgHeader: true,
    })
    setMe(me.profile, me.memberships)
    if (orgId) setActiveOrgId(orgId)
    navigate('/app')
  }

  const onCreateOrg = async (values: CreateOrgForm) => {
    setError(null)
    try {
      const org = await apiRequest<Organization>('/organizations', {
        method: 'POST',
        skipOrgHeader: true,
        body: JSON.stringify(values),
      })
      await refreshAndEnter(org.id)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to create organization')
    }
  }

  const onAcceptInvite = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!inviteToken.trim()) return
    setError(null)
    try {
      const org = await apiRequest<Organization>(`/organizations/invitations/accept?token=${encodeURIComponent(inviteToken.trim())}`, {
        method: 'POST',
        skipOrgHeader: true,
      })
      await refreshAndEnter(org.id)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Invalid or expired invitation token')
    }
  }

  return (
    <div className="min-h-screen bg-muted/30 p-6 flex items-center justify-center">
      <div className="max-w-4xl w-full grid md:grid-cols-2 gap-6">
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2 text-primary mb-1">
              <Building2 className="h-5 w-5" />
              <span className="text-xs font-semibold uppercase tracking-wider">New Workspace</span>
            </div>
            <CardTitle>Register an Organization</CardTitle>
          </CardHeader>
          <CardContent>
            {error && <div className="mb-3 rounded-md bg-destructive/10 text-destructive p-2.5 text-sm">{error}</div>}
            <form onSubmit={handleSubmit(onCreateOrg)} className="space-y-3">
              <div>
                <label className="text-sm font-medium">Organization Name</label>
                <Input placeholder="Acme Engineering or National Tech University" {...register('name')} />
                {errors.name && <p className="text-xs text-destructive">{errors.name.message}</p>}
              </div>
              <div>
                <label className="text-sm font-medium">Workspace Slug</label>
                <Input placeholder="acme-eng" {...register('slug')} />
                {errors.slug && <p className="text-xs text-destructive">{errors.slug.message}</p>}
              </div>
              <div>
                <label className="text-sm font-medium">Type</label>
                <select className="w-full h-9 rounded-md border bg-background px-3 text-sm" {...register('org_type')}>
                  <option value="company">IT / Corporate Company</option>
                  <option value="university">University</option>
                  <option value="college">College</option>
                  <option value="institute">Educational Institute</option>
                  <option value="community">Community</option>
                  <option value="private">Private Organization</option>
                </select>
              </div>
              <div>
                <label className="text-sm font-medium">Description</label>
                <Textarea placeholder="Internal collaboration & knowledge hub..." {...register('description')} />
              </div>
              <Button type="submit" className="w-full" disabled={isSubmitting}>
                {isSubmitting ? 'Creating...' : 'Create Organization Workspace'}
              </Button>
            </form>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center gap-2 text-primary mb-1">
              <KeyRound className="h-5 w-5" />
              <span className="text-xs font-semibold uppercase tracking-wider">Invitation</span>
            </div>
            <CardTitle>Join via Invitation Token</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={onAcceptInvite} className="space-y-4">
              <p className="text-sm text-muted-foreground">
                Have an invite token from your organization administrator? Paste it below to join immediately.
              </p>
              <Input
                value={inviteToken}
                onChange={(e) => setInviteToken(e.target.value)}
                placeholder="Paste invitation token..."
              />
              <Button type="submit" variant="secondary" className="w-full">
                Join Organization
              </Button>
            </form>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
