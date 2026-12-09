import type { ReactNode } from 'react'
import { Loader2, Play } from 'lucide-react'
import { Button } from '@/components/ui/button'

interface RunBarProps {
  running: boolean
  onRun: () => void
  disabled?: boolean
  label?: string
  /** Controls shown beside the button (pickers, switches). */
  children?: ReactNode
}

/** Run button with an explicit loading state; disabled while a request is in flight. */
export function RunBar({ running, onRun, disabled, label = 'Run', children }: RunBarProps) {
  return (
    <div className="flex flex-wrap items-center gap-3">
      <Button type="button" onClick={onRun} disabled={running || disabled}>
        {running ? <Loader2 className="animate-spin" /> : <Play />}
        {running ? 'Running…' : label}
      </Button>
      {children}
      <span className="ml-auto hidden text-xs text-muted-foreground sm:inline">
        Ctrl+Enter runs
      </span>
    </div>
  )
}
