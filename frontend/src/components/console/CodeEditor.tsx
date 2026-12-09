import { useRef } from 'react'
import type { KeyboardEvent } from 'react'
import { Textarea } from '@/components/ui/textarea'
import { cn } from '@/lib/utils'

interface CodeEditorProps {
  value: string
  onChange: (value: string) => void
  /** Called on Ctrl/Cmd+Enter. */
  onRun?: () => void
  label: string
  rows?: number
  placeholder?: string
  invalid?: boolean
  className?: string
}

const INDENT = '  '

/**
 * Mono textarea for queries: Ctrl/Cmd+Enter runs, Tab inserts two spaces. Press Escape first
 * to let Tab move focus instead, so keyboard users are never trapped.
 */
export function CodeEditor({
  value,
  onChange,
  onRun,
  label,
  rows = 8,
  placeholder,
  invalid,
  className,
}: CodeEditorProps) {
  const releaseTab = useRef(false)

  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && (event.metaKey || event.ctrlKey)) {
      event.preventDefault()
      onRun?.()
      return
    }
    if (event.key === 'Escape') {
      releaseTab.current = true
      return
    }
    if (event.key === 'Tab' && !event.shiftKey && !releaseTab.current) {
      event.preventDefault()
      const target = event.currentTarget
      const { selectionStart, selectionEnd } = target
      onChange(value.slice(0, selectionStart) + INDENT + value.slice(selectionEnd))
      requestAnimationFrame(() => {
        target.selectionStart = target.selectionEnd = selectionStart + INDENT.length
      })
      return
    }
    releaseTab.current = false
  }

  return (
    <Textarea
      aria-label={label}
      aria-invalid={invalid || undefined}
      className={cn('font-mono text-[13px] leading-5', className)}
      rows={rows}
      spellCheck={false}
      autoCapitalize="off"
      autoCorrect="off"
      placeholder={placeholder}
      value={value}
      onChange={(event) => onChange(event.target.value)}
      onKeyDown={onKeyDown}
    />
  )
}
