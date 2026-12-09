import { useId, useState } from 'react'
import { Check, ChevronDown, ChevronRight, Copy } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { useCopy } from '@/hooks/useCopy'
import { cn } from '@/lib/utils'

interface JsonViewProps {
  value: unknown
  /** Heading for the toggle, e.g. "Response". */
  label?: string
  defaultOpen?: boolean
  className?: string
}

/** Collapsible, copyable JSON in mono. */
export function JsonView({ value, label = 'JSON', defaultOpen = true, className }: JsonViewProps) {
  const [open, setOpen] = useState(defaultOpen)
  const { copied, copy } = useCopy()
  const panelId = useId()
  const text = JSON.stringify(value, null, 2) ?? 'null'

  return (
    <div className={cn('rounded-lg border bg-card', className)}>
      <div className="flex items-center justify-between gap-2 border-b px-2 py-1">
        <Button
          type="button"
          variant="ghost"
          size="sm"
          aria-expanded={open}
          aria-controls={panelId}
          onClick={() => setOpen((current) => !current)}
        >
          {open ? <ChevronDown /> : <ChevronRight />}
          {label}
        </Button>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={() => void copy(text, label)}
          aria-label={`Copy ${label.toLowerCase()}`}
        >
          {copied ? <Check /> : <Copy />}
          Copy
        </Button>
      </div>
      {open && (
        <pre
          id={panelId}
          tabIndex={0}
          className="max-h-96 overflow-auto p-3 font-mono text-xs leading-5"
        >
          {text}
        </pre>
      )}
    </div>
  )
}
