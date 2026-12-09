import { AlertTriangle } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { describeError } from '@/lib/api-error'
import { cn } from '@/lib/utils'

interface ErrorStateProps {
  /** Anything thrown; ApiError carries the request id for support. */
  error: unknown
  /** What failed, in the user's terms: "Could not load services". */
  title: string
  /** What to do next. Defaults to a retry hint when `onRetry` is given. */
  hint?: string
  onRetry?: () => void
  className?: string
}

export function ErrorState({ error, title, hint, onRetry, className }: ErrorStateProps) {
  const { message, requestId } = describeError(error)
  return (
    <div
      role="alert"
      className={cn('flex flex-col items-start gap-3 rounded-lg border bg-card p-5', className)}
    >
      <div className="flex items-start gap-3">
        <AlertTriangle className="mt-0.5 size-4 shrink-0 text-destructive" aria-hidden="true" />
        <div className="space-y-1">
          <p className="font-semibold">{title}</p>
          <p className="text-muted-foreground">{message}</p>
          {(hint ?? onRetry) && (
            <p className="text-muted-foreground">{hint ?? 'Check the service and try again.'}</p>
          )}
          {requestId && (
            <p className="font-mono text-xs text-muted-foreground">Request ID {requestId}</p>
          )}
        </div>
      </div>
      {onRetry && (
        <Button type="button" variant="outline" size="sm" onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  )
}
