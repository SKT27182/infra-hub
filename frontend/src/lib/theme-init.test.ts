// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import script from '../../public/theme-init.js?raw'
import html from '../../index.html?raw'

const root = document.documentElement

function run(stored: string | null, prefersLight = false) {
  localStorage.clear()
  if (stored !== null) localStorage.setItem('infra-hub-theme', stored)
  vi.stubGlobal('matchMedia', () => ({ matches: prefersLight }))
  root.className = ''
  new Function(script)()
}

afterEach(() => vi.unstubAllGlobals())

describe('theme-init.js', () => {
  it('defaults to dark and applies the stored theme before paint', () => {
    run(null)
    expect(root.className).toBe('dark')
    run('light')
    expect(root.className).toBe('light')
    run('dark')
    expect(root.className).toBe('dark')
  })

  it('follows the system preference for "system"', () => {
    run('system', true)
    expect(root.className).toBe('light')
    run('system', false)
    expect(root.className).toBe('dark')
  })

  it('survives unavailable storage', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    root.className = ''
    new Function(script)()
    expect(root.className).toBe('dark')
    vi.restoreAllMocks()
  })

  it('is an external file, not inline, and is loaded before the app bundle', () => {
    expect(html.indexOf('/theme-init.js')).toBeGreaterThan(-1)
    expect(html.indexOf('/theme-init.js')).toBeLessThan(html.indexOf('/src/main.tsx'))
    expect(html).not.toMatch(/<script(?![^>]*\bsrc=)[^>]*>/)
  })
})
