export type AccentId = 'ultramarine' | 'teal' | 'violet' | 'magenta' | 'amber'

export const ACCENT_STORAGE_KEY = 'app-accent'

export interface AccentTokens {
  /** Accent used for text, focus rings and primary buttons. */
  primary: string
  /** Text colour on a primary button. */
  primaryForeground: string
}

export interface AccentPreset {
  id: AccentId
  label: string
  light: AccentTokens
  dark: AccentTokens
}

/**
 * Presets keep WCAG AA (4.5:1) for the accent as text on the page and panel backgrounds and
 * for the button label on the accent, in both themes (verified in accent-presets.test.ts).
 */
export const ACCENT_PRESETS: AccentPreset[] = [
  {
    id: 'ultramarine',
    label: 'Ultramarine',
    light: { primary: '#4453d6', primaryForeground: '#ffffff' },
    dark: { primary: '#7b8cff', primaryForeground: '#1a1e24' },
  },
  {
    id: 'teal',
    label: 'Teal',
    light: { primary: '#0f766e', primaryForeground: '#ffffff' },
    dark: { primary: '#2dd4bf', primaryForeground: '#1a1e24' },
  },
  {
    id: 'violet',
    label: 'Violet',
    light: { primary: '#7c3aed', primaryForeground: '#ffffff' },
    dark: { primary: '#a78bfa', primaryForeground: '#1a1e24' },
  },
  {
    id: 'magenta',
    label: 'Magenta',
    light: { primary: '#be185d', primaryForeground: '#ffffff' },
    dark: { primary: '#f472b6', primaryForeground: '#1a1e24' },
  },
  {
    id: 'amber',
    label: 'Amber',
    light: { primary: '#a95b05', primaryForeground: '#ffffff' },
    dark: { primary: '#f5b342', primaryForeground: '#1a1e24' },
  },
]

export const DEFAULT_ACCENT_ID: AccentId = 'ultramarine'

export function loadAccentId(): AccentId {
  try {
    const stored = localStorage.getItem(ACCENT_STORAGE_KEY)
    const match = ACCENT_PRESETS.find((preset) => preset.id === stored)
    if (match) return match.id
  } catch {
    // Storage unavailable: use the default accent.
  }
  return DEFAULT_ACCENT_ID
}

export function saveAccentId(id: AccentId): void {
  try {
    localStorage.setItem(ACCENT_STORAGE_KEY, id)
  } catch {
    // The preference simply will not persist.
  }
}

/** Override the interactive accent on <html>; status colours are never touched. */
export function applyAccentTokens(id: AccentId, mode: 'light' | 'dark'): void {
  const preset = ACCENT_PRESETS.find((p) => p.id === id) ?? ACCENT_PRESETS[0]
  const tokens = mode === 'dark' ? preset.dark : preset.light
  const root = document.documentElement
  root.style.setProperty('--primary', tokens.primary)
  root.style.setProperty('--primary-foreground', tokens.primaryForeground)
  root.style.setProperty('--ring', tokens.primary)
  root.dataset.accent = id
}
