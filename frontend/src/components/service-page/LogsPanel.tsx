import { useEffect, useRef, useState } from 'react'
import { Copy, RefreshCw } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'
import { ErrorState } from '@/components/ErrorState'
import { PickSelect } from '@/components/console/PickSelect'
import { useServiceLogs } from '@/hooks'
import { useCopy } from '@/hooks/useCopy'
import { describeError } from '@/lib/api-error'
import { cn } from '@/lib/utils'

const TAILS = ['100', '500', '1000'] as const
const PIN_THRESHOLD_PX = 24

/** Container logs: tail size, optional 10 s refresh, wrap, copy; sticks to the bottom unless scrolled up. */
export function LogsPanel({ name, displayName }: { name: string; displayName: string }) {
  const [tail, setTail] = useState<string>('100')
  const [autoRefresh, setAutoRefresh] = useState(false)
  const [wrap, setWrap] = useState(false)
  const logs = useServiceLogs(name, Number(tail), autoRefresh)
  const { copy } = useCopy()
  const box = useRef<HTMLPreElement>(null)
  const pinned = useRef(true)

  useEffect(() => {
    const element = box.current
    if (element && pinned.current) element.scrollTop = element.scrollHeight
  }, [logs.data])

  const onScroll = () => {
    const element = box.current
    if (!element) return
    pinned.current =
      element.scrollHeight - element.scrollTop - element.clientHeight < PIN_THRESHOLD_PX
  }

  const text = logs.data?.logs ?? ''
  const dockerDown = logs.error ? describeError(logs.error).status === 503 : false

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-4">
        <PickSelect
          label="Lines to show"
          value={tail}
          onChange={setTail}
          options={TAILS.map((value) => ({ value, label: `Last ${value} lines` }))}
          className="min-w-40"
        />
        <div className="flex items-center gap-2">
          <Switch id="logs-auto" checked={autoRefresh} onCheckedChange={setAutoRefresh} />
          <Label htmlFor="logs-auto">Refresh every 10 s</Label>
        </div>
        <div className="flex items-center gap-2">
          <Switch id="logs-wrap" checked={wrap} onCheckedChange={setWrap} />
          <Label htmlFor="logs-wrap">Wrap lines</Label>
        </div>
        <div className="ml-auto flex gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => void logs.refetch()}
            disabled={logs.isFetching}
          >
            <RefreshCw className={cn(logs.isFetching && 'animate-spin')} /> Refresh
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={!text}
            onClick={() => void copy(text, 'Logs')}
          >
            <Copy /> Copy all
          </Button>
        </div>
      </div>

      {logs.isLoading && <Skeleton className="h-96" />}
      {logs.error && (
        <ErrorState
          error={logs.error}
          title={dockerDown ? 'Docker is unavailable' : `Could not load ${displayName} logs`}
          hint={dockerDown ? 'Start Docker, then refresh.' : undefined}
          onRetry={() => void logs.refetch()}
        />
      )}
      {logs.data && (
        <pre
          ref={box}
          onScroll={onScroll}
          tabIndex={0}
          aria-label={`${displayName} logs`}
          className={cn(
            'h-[28rem] overflow-auto rounded-lg border bg-card p-3 font-mono text-xs leading-5',
            wrap ? 'break-all whitespace-pre-wrap' : 'whitespace-pre',
          )}
        >
          {text || 'This container has not written any logs yet.'}
        </pre>
      )}
    </div>
  )
}
