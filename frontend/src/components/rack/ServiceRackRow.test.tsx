// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import { ServiceRackRow } from './ServiceRackRow'
import type { ServiceOverview } from '@/lib/api'
import { STOPPED, makeOverview } from '@/test/fixtures'

function renderRow(service: ServiceOverview, pending: 'start' | 'stop' | 'restart' | null = null) {
  const onAction = vi.fn()
  const onAdminAction = vi.fn()
  render(
    <MemoryRouter>
      <ul>
        <ServiceRackRow
          service={service}
          pending={pending}
          adminPending={null}
          onAction={onAction}
          onAdminAction={onAdminAction}
        />
      </ul>
    </MemoryRouter>,
  )
  return { onAction, onAdminAction }
}

const postgres = (overrides = {}) =>
  makeOverview(
    {
      name: 'postgres',
      display_name: 'PostgreSQL',
      container_name: 'infra-postgres',
      ports: ['54321:5432/tcp'],
      admin_url: 'http://127.0.0.1:5050',
      admin: { container_name: 'infra-pgadmin', running: false, healthy: false, status: 'created' },
      ...overrides,
    },
    { label: 'databases', value: 12 },
  )

describe('ServiceRackRow', () => {
  it('shows Stop and Restart (not Start) for a running service, with metric and endpoint', () => {
    renderRow(makeOverview())
    expect(screen.getByRole('button', { name: 'Stop Redis' })).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Restart Redis' })).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Start Redis' })).toBeNull()
    expect(screen.getByText('3,401').className).toContain('font-mono')
    expect(screen.getByText('keys').className).not.toContain('font-mono')
    expect(screen.getByText('8.8.6')).toBeTruthy()
    expect(screen.getByText('redis://127.0.0.1:63791')).toBeTruthy()
    expect(screen.getByText('Running')).toBeTruthy()
  })

  it('shows only Start for a stopped service and a dash for a missing metric', () => {
    renderRow(makeOverview(STOPPED, { label: 'keys', value: null }))
    expect(screen.getByRole('button', { name: 'Start Redis' })).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Stop Redis' })).toBeNull()
    expect(screen.getByLabelText('Not available')).toBeTruthy()
    expect(screen.getByText('Stopped')).toBeTruthy()
  })

  it('asks before stopping and warns about other projects', async () => {
    const { onAction } = renderRow(makeOverview())
    await userEvent.click(screen.getByRole('button', { name: 'Stop Redis' }))
    expect(onAction).not.toHaveBeenCalled()
    expect(screen.getByText(/other projects/i)).toBeTruthy()
    await userEvent.click(screen.getByRole('button', { name: 'Stop Redis', hidden: false }))
    expect(onAction).toHaveBeenCalledWith('stop')
  })

  it('restarts without confirmation', async () => {
    const { onAction } = renderRow(makeOverview())
    await userEvent.click(screen.getByRole('button', { name: 'Restart Redis' }))
    expect(onAction).toHaveBeenCalledWith('restart')
  })

  it('disables the admin toggle while the primary service is stopped', () => {
    renderRow(postgres(STOPPED))
    const toggle = screen.getByRole('switch', { name: 'pgAdmin' }) as HTMLButtonElement
    expect(toggle.disabled).toBe(true)
  })

  it('starts the admin UI from the toggle when the primary is running', async () => {
    const { onAdminAction } = renderRow(postgres())
    await userEvent.click(screen.getByRole('switch', { name: 'pgAdmin' }))
    expect(onAdminAction).toHaveBeenCalledWith('start')
  })

  it('offers an external Open link once the admin UI runs', () => {
    renderRow(
      postgres({
        admin: { container_name: 'infra-pgadmin', running: true, healthy: true, status: 'running' },
      }),
    )
    const link = screen.getByRole('link', { name: /Open pgAdmin/ })
    expect(link.getAttribute('target')).toBe('_blank')
    expect(link.getAttribute('rel')).toBe('noopener noreferrer')
  })

  it('pulses the lamp and disables controls while an action is pending', () => {
    renderRow(makeOverview(), 'restart')
    expect(screen.getByText('Restarting')).toBeTruthy()
    expect(
      (screen.getByRole('button', { name: 'Restart Redis' }) as HTMLButtonElement).disabled,
    ).toBe(true)
  })
})
