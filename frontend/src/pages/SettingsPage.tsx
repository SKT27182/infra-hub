import { useState } from 'react'
import type { FormEvent } from 'react'
import { toast } from 'sonner'
import { AccentPicker } from '@/components/AccentPicker'
import { PageHeader } from '@/components/PageHeader'
import { useTheme, type Theme } from '@/components/theme-provider'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useAuth } from '@/context/AuthContext'
import { useChangePassword, useUpdateProfile } from '@/hooks'
import { describeError } from '@/lib/api-error'

const MIN_PASSWORD = 12
const MAX_PASSWORD = 256
const THEME_OPTIONS: { value: Theme; label: string }[] = [
  { value: 'dark', label: 'Dark' },
  { value: 'light', label: 'Light' },
  { value: 'system', label: 'Match system' },
]

function FieldError({ message }: { message: string | null }) {
  return message ? (
    <p role="alert" className="text-destructive">
      {message}
    </p>
  ) : null
}

function ProfileCard() {
  const { user, refreshUser } = useAuth()
  const update = useUpdateProfile()
  const [name, setName] = useState(user?.name ?? '')
  const [error, setError] = useState<string | null>(null)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    const trimmed = name.trim()
    if (!trimmed) {
      setError('Enter a display name.')
      return
    }
    setError(null)
    try {
      await update.mutateAsync(trimmed)
      await refreshUser()
      toast.success('Profile saved')
    } catch (caught) {
      setError(describeError(caught).message)
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Profile</CardTitle>
        <CardDescription>How you appear in Infra Hub.</CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit} className="max-w-md space-y-4">
          <div className="space-y-2">
            <Label htmlFor="profile-email">Email</Label>
            <Input id="profile-email" type="email" value={user?.email ?? ''} disabled readOnly />
          </div>
          <div className="space-y-2">
            <Label htmlFor="profile-name">Display name</Label>
            <Input
              id="profile-name"
              value={name}
              maxLength={255}
              onChange={(event) => setName(event.target.value)}
            />
          </div>
          <FieldError message={error} />
          <Button type="submit" disabled={update.isPending}>
            {update.isPending ? 'Saving…' : 'Save profile'}
          </Button>
        </form>
      </CardContent>
    </Card>
  )
}

function PasswordCard() {
  const { refreshUser } = useAuth()
  const change = useChangePassword()
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState<string | null>(null)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (next.length < MIN_PASSWORD || next.length > MAX_PASSWORD) {
      setError(`Use ${MIN_PASSWORD} to ${MAX_PASSWORD} characters for the new password.`)
      return
    }
    if (next !== confirm) {
      setError('The new password and its confirmation do not match.')
      return
    }
    setError(null)
    try {
      await change.mutateAsync({ currentPassword: current, newPassword: next })
      setCurrent('')
      setNext('')
      setConfirm('')
      await refreshUser()
      toast.success('Password changed', { description: 'Your other sessions were signed out.' })
    } catch (caught) {
      setError(describeError(caught).message)
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Password</CardTitle>
        <CardDescription>
          Changing your password signs out every other session. This one stays signed in.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit} className="max-w-md space-y-4">
          <div className="space-y-2">
            <Label htmlFor="current-password">Current password</Label>
            <Input
              id="current-password"
              type="password"
              autoComplete="current-password"
              value={current}
              onChange={(event) => setCurrent(event.target.value)}
              required
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="new-password">New password</Label>
            <Input
              id="new-password"
              type="password"
              autoComplete="new-password"
              value={next}
              onChange={(event) => setNext(event.target.value)}
              required
            />
            <p className="text-xs text-muted-foreground">
              {MIN_PASSWORD} to {MAX_PASSWORD} characters.
            </p>
          </div>
          <div className="space-y-2">
            <Label htmlFor="confirm-password">Confirm new password</Label>
            <Input
              id="confirm-password"
              type="password"
              autoComplete="new-password"
              value={confirm}
              onChange={(event) => setConfirm(event.target.value)}
              required
            />
          </div>
          <FieldError message={error} />
          <Button type="submit" disabled={change.isPending}>
            {change.isPending ? 'Changing…' : 'Change password'}
          </Button>
        </form>
      </CardContent>
    </Card>
  )
}

function AppearanceCard() {
  const { theme, setTheme } = useTheme()
  return (
    <Card>
      <CardHeader>
        <CardTitle>Appearance</CardTitle>
        <CardDescription>Theme and accent colour for this browser.</CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        <div className="space-y-2">
          <p className="font-medium">Theme</p>
          <div role="group" aria-label="Theme" className="flex flex-wrap gap-2">
            {THEME_OPTIONS.map((option) => (
              <Button
                key={option.value}
                type="button"
                size="sm"
                variant={theme === option.value ? 'default' : 'outline'}
                aria-pressed={theme === option.value}
                onClick={() => setTheme(option.value)}
              >
                {option.label}
              </Button>
            ))}
          </div>
        </div>
        <div className="space-y-2">
          <p className="font-medium">Accent colour</p>
          <p className="text-xs text-muted-foreground">
            Used for buttons, links and focus. Status colours never change.
          </p>
          <AccentPicker />
        </div>
      </CardContent>
    </Card>
  )
}

function SessionCard() {
  const { logout } = useAuth()
  return (
    <Card>
      <CardHeader>
        <CardTitle>Session</CardTitle>
        <CardDescription>
          Signing out ends this session and every other session of your account, on all devices.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <Button type="button" variant="outline" onClick={() => void logout()}>
          Sign out of all devices
        </Button>
      </CardContent>
    </Card>
  )
}

export function SettingsPage() {
  return (
    <>
      <PageHeader title="Settings" description="Your account and how Infra Hub looks." />
      <div className="max-w-3xl space-y-6">
        <ProfileCard />
        <PasswordCard />
        <AppearanceCard />
        <SessionCard />
      </div>
    </>
  )
}
