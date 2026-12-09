// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, useLocation, useNavigate } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { useTabParam } from './useTabParam'

const TABS = ['overview', 'query', 'logs', 'connect'] as const

function Harness() {
  const [tab, setTab] = useTabParam(TABS)
  const location = useLocation()
  const navigate = useNavigate()
  return (
    <div>
      <p data-testid="tab">{tab}</p>
      <p data-testid="search">{location.search}</p>
      {TABS.map((id) => (
        <button key={id} onClick={() => setTab(id)}>
          {id}
        </button>
      ))}
      <button onClick={() => navigate(-1)}>back</button>
    </div>
  )
}

const renderAt = (url: string) =>
  render(
    <MemoryRouter initialEntries={[url]}>
      <Harness />
    </MemoryRouter>,
  )

describe('useTabParam', () => {
  it('reads the tab from the URL and falls back to the first tab', () => {
    renderAt('/services/redis?tab=logs')
    expect(screen.getByTestId('tab').textContent).toBe('logs')
  })

  it('ignores unknown values', () => {
    renderAt('/services/redis?tab=nope')
    expect(screen.getByTestId('tab').textContent).toBe('overview')
  })

  it('writes the tab to the URL, drops it for the first tab, and follows back', async () => {
    renderAt('/services/redis')
    await userEvent.click(screen.getByText('connect'))
    expect(screen.getByTestId('search').textContent).toBe('?tab=connect')
    await userEvent.click(screen.getByText('overview'))
    expect(screen.getByTestId('search').textContent).toBe('')
    await userEvent.click(screen.getByText('back'))
    expect(screen.getByTestId('tab').textContent).toBe('connect')
    await userEvent.click(screen.getByText('back'))
    expect(screen.getByTestId('tab').textContent).toBe('overview')
  })
})
