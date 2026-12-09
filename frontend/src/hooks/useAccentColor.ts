import { useCallback, useEffect, useState } from 'react'
import { useTheme } from '@/components/theme-provider'
import { type AccentId, applyAccentTokens, loadAccentId, saveAccentId } from '@/lib/accent-presets'

export function useAccentColor() {
  const { resolvedTheme } = useTheme()
  const [accentId, setAccentId] = useState<AccentId>(loadAccentId)

  useEffect(() => {
    applyAccentTokens(accentId, resolvedTheme)
  }, [accentId, resolvedTheme])

  const setAccent = useCallback((id: AccentId) => {
    saveAccentId(id)
    setAccentId(id)
  }, [])

  return { accentId, setAccent }
}
