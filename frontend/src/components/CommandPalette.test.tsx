// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { CommandPalette, type PaletteService } from './CommandPalette'

const services: PaletteService[] = [
  { name: 'redis', displayName: 'Redis', state: 'running' },
  { name: 'rustfs', displayName: 'RustFS', state: 'stopped' },
]

function setup() {
  const handlers = {
    onOpenChange: vi.fn(),
    onNavigate: vi.fn(),
    onServiceAction: vi.fn(),
    onToggleTheme: vi.fn(),
    onSignOut: vi.fn(),
  }
  render(<CommandPalette open services={services} {...handlers} />)
  return handlers
}

describe('CommandPalette', () => {
  it('filters by what is typed', async () => {
    setup()
    await userEvent.type(screen.getByPlaceholderText(/jump to a page/i), 'restart')
    expect(screen.getByText('Restart Redis')).toBeTruthy()
    expect(screen.queryByText('Start RustFS')).toBeNull()
    expect(screen.queryByText('Containers')).toBeNull()
  })

  it('only offers actions that fit the current state', () => {
    setup()
    expect(screen.getByText('Start RustFS')).toBeTruthy()
    expect(screen.queryByText('Stop RustFS')).toBeNull()
    expect(screen.getByText('Stop Redis')).toBeTruthy()
  })

  it('navigates to a service page and closes', async () => {
    const { onNavigate, onOpenChange } = setup()
    await userEvent.type(screen.getByPlaceholderText(/jump to a page/i), 'open red')
    await userEvent.click(screen.getByText('Open Redis'))
    expect(onNavigate).toHaveBeenCalledWith('/services/redis')
    expect(onOpenChange).toHaveBeenCalledWith(false)
  })

  it('triggers a service action', async () => {
    const { onServiceAction } = setup()
    await userEvent.click(screen.getByText('Start RustFS'))
    expect(onServiceAction).toHaveBeenCalledWith(services[1], 'start')
  })
})
