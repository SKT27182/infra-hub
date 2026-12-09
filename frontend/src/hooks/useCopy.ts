import { useCallback, useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'

const FEEDBACK_MS = 2000

/** Copy text to the clipboard with visible, toast and live-region feedback. */
export function useCopy() {
  const [copied, setCopied] = useState(false)
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)

  useEffect(
    () => () => {
      if (timer.current) clearTimeout(timer.current)
    },
    [],
  )

  const copy = useCallback(async (text: string, what = 'Value') => {
    try {
      await navigator.clipboard.writeText(text)
    } catch {
      toast.error('Could not copy', { description: 'Select the text and copy it manually.' })
      return false
    }
    setCopied(true)
    toast.success(`${what} copied`)
    if (timer.current) clearTimeout(timer.current)
    timer.current = setTimeout(() => setCopied(false), FEEDBACK_MS)
    return true
  }, [])

  return { copied, copy }
}
