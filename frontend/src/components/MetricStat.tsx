import { cn } from '@/lib/utils'

interface MetricStatProps {
  label: string
  /** Null or undefined renders an em dash ("not available"). */
  value: number | string | null | undefined
  className?: string
}

const NUMBER = new Intl.NumberFormat('en-US')

export function MetricStat({ label, value, className }: MetricStatProps) {
  const text =
    value === null || value === undefined
      ? '—'
      : typeof value === 'number'
        ? NUMBER.format(value)
        : value
  return (
    <div className={cn('flex flex-col gap-0.5', className)}>
      <span className="font-mono text-xl leading-6 font-medium tabular-nums">{text}</span>
      <span className="text-xs text-muted-foreground">{label}</span>
    </div>
  )
}
