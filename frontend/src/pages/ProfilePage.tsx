import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Shield, User } from 'lucide-react'
import { Badge, Button, Card, CardContent, CardHeader, CardTitle, Input, Textarea } from '@/components/ui/primitives'
import { apiRequest } from '@/services/api'
import { useAppStore } from '@/stores/useAppStore'
import type { UserProfile } from '@/types'

interface SessionItem {
  id: string
  device_label: string
  ip_address?: string | null
  is_active: boolean
  last_active_at: string
}

export function ProfilePage() {
  const qc = useQueryClient()
  const { profile, setMe, memberships } = useAppStore()
  const [fullName, setFullName] = useState(profile?.full_name || '')
  const [username, setUsername] = useState(profile?.username || '')
  const [designation, setDesignation] = useState(profile?.designation || '')
  const [departmentLabel, setDepartmentLabel] = useState(profile?.department_label || '')
  const [academicId, setAcademicId] = useState(profile?.academic_or_employee_id || '')
  const [bio, setBio] = useState(profile?.bio || '')
  const [saved, setSaved] = useState(false)

  const { data: sessions } = useQuery({
    queryKey: ['my-sessions'],
    queryFn: () => apiRequest<SessionItem[]>('/auth/sessions', { skipOrgHeader: true }),
  })

  const updateProfile = useMutation({
    mutationFn: () =>
      apiRequest<UserProfile>('/auth/me', {
        method: 'PATCH',
        skipOrgHeader: true,
        body: JSON.stringify({
          full_name: fullName,
          username: username || null,
          designation,
          department_label: departmentLabel,
          academic_or_employee_id: academicId,
          bio,
        }),
      }),
    onSuccess: (updated) => {
      setMe(updated, memberships)
      setSaved(true)
    },
  })

  const revokeSession = useMutation({
    mutationFn: (id: string) => apiRequest(`/auth/sessions/${id}`, { method: 'DELETE', skipOrgHeader: true }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['my-sessions'] }),
  })

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight flex items-center gap-2"><User className="h-6 w-6" /> My Profile</h1>
        <p className="text-sm text-muted-foreground">Manage your organizational identity, designation, and active sessions.</p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Profile Details</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="grid sm:grid-cols-2 gap-3">
            <div>
              <label className="text-xs font-medium">Full Name</label>
              <Input value={fullName} onChange={(e) => setFullName(e.target.value)} />
            </div>
            <div>
              <label className="text-xs font-medium">Username</label>
              <Input value={username} onChange={(e) => setUsername(e.target.value)} placeholder="e.g. priya.sharma" />
            </div>
            <div>
              <label className="text-xs font-medium">Designation / Role Title</label>
              <Input value={designation} onChange={(e) => setDesignation(e.target.value)} placeholder="Senior Engineer / Associate Professor" />
            </div>
            <div>
              <label className="text-xs font-medium">Department</label>
              <Input value={departmentLabel} onChange={(e) => setDepartmentLabel(e.target.value)} placeholder="Computer Science" />
            </div>
            <div className="sm:col-span-2">
              <label className="text-xs font-medium">Student Year / Employee ID</label>
              <Input value={academicId} onChange={(e) => setAcademicId(e.target.value)} placeholder="EMP-2041 or 3rd Year B.Tech" />
            </div>
            <div className="sm:col-span-2">
              <label className="text-xs font-medium">Bio</label>
              <Textarea value={bio} onChange={(e) => setBio(e.target.value)} />
            </div>
          </div>
          {saved && <p className="text-xs text-primary">Profile updated.</p>}
          <Button onClick={() => updateProfile.mutate()} disabled={updateProfile.isPending}>
            {updateProfile.isPending ? 'Saving...' : 'Save Profile'}
          </Button>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base flex items-center gap-2"><Shield className="h-4 w-4" /> Active Sessions</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2">
          {sessions?.length === 0 && <p className="text-xs text-muted-foreground">No tracked device sessions yet.</p>}
          {sessions?.map((s) => (
            <div key={s.id} className="flex items-center justify-between border-b pb-2 last:border-b-0 text-sm">
              <div>
                <div className="font-medium">{s.device_label}</div>
                <div className="text-xs text-muted-foreground">
                  IP: {s.ip_address || 'unknown'} · Last active {new Date(s.last_active_at).toLocaleString()}
                </div>
              </div>
              {s.is_active ? (
                <Button size="sm" variant="destructive" onClick={() => revokeSession.mutate(s.id)}>Revoke</Button>
              ) : (
                <Badge variant="outline">Revoked</Badge>
              )}
            </div>
          ))}
        </CardContent>
      </Card>
    </div>
  )
}
