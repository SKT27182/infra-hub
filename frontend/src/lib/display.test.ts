import { describe, expect, it } from 'vitest'

import { userDisplayName, userInitial } from './display'

describe('userDisplayName', () => {
  it('prefers the trimmed name', () => {
    expect(userDisplayName({ name: '  Ada Lovelace ', email: 'ada@example.com' })).toBe(
      'Ada Lovelace',
    )
  })

  it('falls back to the email local part', () => {
    expect(userDisplayName({ name: ' ', email: 'ada@example.com' })).toBe('ada')
  })

  it('falls back to a generic label without a user', () => {
    expect(userDisplayName(null)).toBe('User')
  })
})

describe('userInitial', () => {
  it('uppercases the first letter of the display name', () => {
    expect(userInitial({ email: 'ada@example.com' })).toBe('A')
  })
})
