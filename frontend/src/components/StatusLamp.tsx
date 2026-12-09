import { cn } from '@/lib/utils'
import { LAMP_LABELS, TRANSITIONAL_STATES, type LampState } from '@/lib/service-state'

const LAMP_STYLES: Record<LampState, string> = {
  running: 'bg-status-running',
  starting: 'bg-status-warning',
  stopping: 'bg-status-warning',
  restarting: 'bg-status-warning',
  unhealthy: 'bg-status-warning',
  stopped: 'border-2 border-status-stopped',
  'on-demand': 'border-2 border-status-stopped',
  error: 'bg-status-error',
  unavailable: 'bg-status-error',
}

interface StatusLampProps {
  state: LampState
  /** Overrides the default text for the state, e.g. "Not created". */
  label?: string
  /** Hide the visible text; it stays available to assistive technology. */
  showLabel?: boolean
  /** Defaults to pulsing while the state is transitional. */
  pulse?: boolean
  className?: string
}

/**
 * A status lamp is never colour alone: the state is always spelled out in text. Stopped and
 * on-demand lamps are hollow so they differ from lit ones without relying on hue.
 */
export function StatusLamp({ state, label, showLabel = true, pulse, className }: StatusLampProps) {
  const text = label ?? LAMP_LABELS[state]
  const pulsing = pulse ?? TRANSITIONAL_STATES.includes(state)
  return (
    <span className={cn('inline-flex items-center gap-2', className)} data-state={state}>
      <span
        aria-hidden="true"
        className={cn(
          'inline-block size-2.5 shrink-0 rounded-full',
          LAMP_STYLES[state],
          pulsing && 'animate-lamp',
        )}
      />
      <span className={showLabel ? undefined : 'sr-only'}>{text}</span>
    </span>
  )
}
