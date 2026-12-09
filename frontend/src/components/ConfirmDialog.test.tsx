// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { ConfirmDialog } from './ConfirmDialog'

function setup(confirmText?: string) {
  const onConfirm = vi.fn()
  const onOpenChange = vi.fn()
  render(
    <ConfirmDialog
      open
      onOpenChange={onOpenChange}
      title="Drop database analytics?"
      description="This cannot be undone."
      confirmLabel="Drop database"
      confirmText={confirmText}
      destructive
      onConfirm={onConfirm}
    />,
  )
  return { onConfirm, onOpenChange }
}

describe('ConfirmDialog', () => {
  it('confirms immediately without type-to-confirm', async () => {
    const { onConfirm } = setup()
    await userEvent.click(screen.getByRole('button', { name: 'Drop database' }))
    expect(onConfirm).toHaveBeenCalledTimes(1)
  })

  it('keeps the action disabled until the exact name is typed', async () => {
    const { onConfirm } = setup('analytics')
    const confirm = screen.getByRole('button', { name: 'Drop database' }) as HTMLButtonElement
    expect(confirm.disabled).toBe(true)

    const input = screen.getByLabelText(/to confirm/i)
    await userEvent.type(input, 'analytic')
    expect(confirm.disabled).toBe(true)

    await userEvent.type(input, 's')
    expect(confirm.disabled).toBe(false)
    await userEvent.click(confirm)
    expect(onConfirm).toHaveBeenCalledTimes(1)
  })

  it('does not confirm on a near miss', async () => {
    const { onConfirm } = setup('analytics')
    await userEvent.type(screen.getByLabelText(/to confirm/i), 'Analytics{Enter}')
    expect(onConfirm).not.toHaveBeenCalled()
  })
})
