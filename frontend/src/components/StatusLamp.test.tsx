// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { StatusLamp } from './StatusLamp'
import { LAMP_LABELS, type LampState } from '@/lib/service-state'

describe('StatusLamp', () => {
  it.each(Object.entries(LAMP_LABELS) as [LampState, string][])(
    'spells out the %s state as "%s"',
    (state, label) => {
      render(<StatusLamp state={state} />)
      expect(screen.getByText(label)).toBeTruthy()
    },
  )

  it('pulses only while transitioning', () => {
    const { container, rerender } = render(<StatusLamp state="restarting" />)
    expect(container.querySelector('.animate-lamp')).not.toBeNull()
    rerender(<StatusLamp state="running" />)
    expect(container.querySelector('.animate-lamp')).toBeNull()
  })

  it('keeps the label for assistive tech when hidden and allows overrides', () => {
    render(<StatusLamp state="stopped" label="Not created" showLabel={false} />)
    expect(screen.getByText('Not created').className).toContain('sr-only')
  })
})
