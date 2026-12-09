import { useState } from 'react'
import type { FormEvent } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Server } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useAuth } from '@/context/AuthContext'
import { loginUser } from '@/lib/api'
import { describeError, type ErrorDetails } from '@/lib/api-error'
import { safeNextPath } from '@/lib/auth-http'

export function LoginPage() {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<ErrorDetails | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const { login } = useAuth()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault()
    setSubmitting(true)
    setError(null)
    try {
      const user = await loginUser(email, password)
      login(user)
      navigate(safeNextPath(searchParams.get('next')), { replace: true })
    } catch (caught) {
      setError(describeError(caught))
      setSubmitting(false)
    }
  }

  return (
    <div className="flex min-h-dvh items-center justify-center bg-background p-4">
      <div className="w-full max-w-sm">
        <div className="mb-8 flex items-center gap-3">
          <Server className="size-7 text-primary" aria-hidden="true" />
          <div>
            <h1 className="text-2xl leading-8 font-semibold">Infra Hub</h1>
            <p className="text-muted-foreground">Run the shared data services on this machine.</p>
          </div>
        </div>
        <form
          onSubmit={handleSubmit}
          className="space-y-4 rounded-lg border bg-card p-5"
          noValidate
        >
          {error && (
            <div role="alert" className="rounded-md border border-destructive/60 p-3">
              <p className="text-destructive">{error.message}</p>
              {error.requestId && (
                <p className="mt-1 font-mono text-xs text-muted-foreground">
                  Request ID {error.requestId}
                </p>
              )}
            </div>
          )}
          <div className="space-y-2">
            <Label htmlFor="email">Email</Label>
            <Input
              id="email"
              type="email"
              autoComplete="username"
              autoFocus
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              required
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="password">Password</Label>
            <Input
              id="password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              required
            />
          </div>
          <Button type="submit" className="w-full" disabled={submitting}>
            {submitting ? 'Signing in…' : 'Sign in'}
          </Button>
        </form>
        <p className="mt-4 text-center text-xs text-muted-foreground">
          Need an account? Ask whoever runs this Infra Hub to create one.
        </p>
      </div>
    </div>
  )
}
