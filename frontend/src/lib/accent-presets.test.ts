import { describe, expect, it } from 'vitest'
import { ACCENT_PRESETS } from './accent-presets'
import { contrastRatio } from './contrast'

const SURFACES = {
  light: ['#f3f5f7', '#ffffff'],
  dark: ['#1a1e24', '#222831'],
} as const

describe('accent presets', () => {
  it.each(
    ACCENT_PRESETS.flatMap((preset) => [
      [preset.id, 'light'] as const,
      [preset.id, 'dark'] as const,
    ]),
  )('%s passes AA in the %s theme', (id, mode) => {
    const tokens = ACCENT_PRESETS.find((preset) => preset.id === id)![mode]
    for (const surface of SURFACES[mode]) {
      expect(contrastRatio(tokens.primary, surface)).toBeGreaterThanOrEqual(4.5)
    }
    expect(contrastRatio(tokens.primaryForeground, tokens.primary)).toBeGreaterThanOrEqual(4.5)
  })
})
