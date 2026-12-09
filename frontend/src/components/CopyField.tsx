import { Check, Copy } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { useCopy } from '@/hooks/useCopy'
import { cn } from '@/lib/utils'

interface CopyFieldProps {
  value: string
  /** What is being copied, used in the button name and the toast ("Endpoint copied"). */
  label: string
  /** Break long values over several lines instead of cutting them off. */
  wrap?: boolean
  className?: string
}

/** A technical value in mono with a copy button; announces "Copied" politely. */
export function CopyField({ value, label, wrap = false, className }: CopyFieldProps) {
  const { copied, copy } = useCopy()
  return (
    <span className={cn('inline-flex min-w-0 items-center gap-1', className)}>
      <code
        className={cn('min-w-0 font-mono text-[13px]', wrap ? 'break-all' : 'truncate')}
        title={value}
      >
        {value}
      </code>
      <Button
        type="button"
        variant="ghost"
        size="icon-xs"
        className="text-muted-foreground hover:text-foreground"
        aria-label={`Copy ${label.toLowerCase()}`}
        onClick={() => void copy(value, label)}
      >
        {copied ? <Check /> : <Copy />}
      </Button>
      <span role="status" aria-live="polite" className="sr-only">
        {copied ? 'Copied' : ''}
      </span>
    </span>
  )
}
