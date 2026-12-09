// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AuthProvider } from '@/context/AuthContext'
import { LoginPage } from './LoginPage'

function envelope(status: number, code: string, message: string, requestId: string): Response {
  return new Response(JSON.stringify({ error: { code, message, request_id: requestId } }), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

async function submit() {
  render(
    <MemoryRouter>
      <AuthProvider>
        <LoginPage />
      </AuthProvider>
    </MemoryRouter>,
  )
  await userEvent.type(screen.getByLabelText('Email'), 'op@example.com')
  await userEvent.type(screen.getByLabelText('Password'), 'wrong-password')
  await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
}

afterEach(() => vi.unstubAllGlobals())

describe('LoginPage', () => {
  it('shows the rate-limit message and request id inline, then re-enables the form', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        envelope(
          429,
          'rate_limited',
          'Too many sign-in attempts. Try again in 5 minutes.',
          'req-42',
        ),
      ),
    )
    await submit()
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain('Too many sign-in attempts. Try again in 5 minutes.')
    expect(alert.textContent).toContain('req-42')
    expect((screen.getByRole('button', { name: 'Sign in' }) as HTMLButtonElement).disabled).toBe(
      false,
    )
  })

  it('shows bad credentials from the envelope', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        envelope(401, 'authentication_required', 'Incorrect email or password', 'r-1'),
      ),
    )
    await submit()
    expect((await screen.findByRole('alert')).textContent).toContain('Incorrect email or password')
  })

  it('disables the form while the request is in flight', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() => new Promise<Response>(() => undefined)),
    )
    await submit()
    const busy = (await screen.findByRole('button', { name: 'Signing in…' })) as HTMLButtonElement
    expect(busy.disabled).toBe(true)
  })
})
