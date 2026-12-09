import { useCallback } from 'react'
import { useSearchParams } from 'react-router-dom'

/**
 * The active tab lives in `?tab=` so reload, links and back/forward all work. An unknown or
 * missing value falls back to the first tab; choosing the first tab removes the parameter.
 */
export function useTabParam<T extends string>(tabs: readonly T[]): [T, (tab: T) => void] {
  const [params, setParams] = useSearchParams()
  const requested = params.get('tab')
  const active = tabs.find((tab) => tab === requested) ?? tabs[0]

  const setTab = useCallback(
    (tab: T) => {
      const next = new URLSearchParams(params)
      if (tab === tabs[0]) next.delete('tab')
      else next.set('tab', tab)
      setParams(next)
    },
    [params, setParams, tabs],
  )
  return [active, setTab]
}
