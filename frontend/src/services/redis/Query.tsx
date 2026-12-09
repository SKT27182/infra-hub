import { useRef, useState } from 'react'
import type { KeyboardEvent } from 'react'
import { useMutation } from '@tanstack/react-query'
import { Badge } from '@/components/ui/badge'
import { Input } from '@/components/ui/input'
import { RunBar } from '@/components/console/RunBar'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { ErrorState } from '@/components/ErrorState'
import { JsonView } from '@/components/JsonView'
import {
  redisQuery,
  type ApiError,
  type RedisQueryRequest,
  type RedisQueryResponse,
} from '@/lib/api'
import { labelBinary } from '@/services/redis/result'
import { tokenizeCommand } from '@/services/redis/command'

const HISTORY_LIMIT = 20
const CONFIRMATION_REQUIRED = 'confirmation_required'

interface Pending {
  request: RedisQueryRequest
  message: string
}

export function RedisQuery() {
  const [line, setLine] = useState('PING')
  const [parseError, setParseError] = useState<string | null>(null)
  const [pending, setPending] = useState<Pending | null>(null)
  const [history, setHistory] = useState<string[]>([])
  const cursor = useRef<number | null>(null)

  const run = useMutation<RedisQueryResponse, ApiError, RedisQueryRequest>({
    mutationFn: redisQuery,
    onError: (error, request) => {
      if (error.code === CONFIRMATION_REQUIRED) {
        setPending({ request, message: error.message })
      }
    },
  })

  const remember = (command: string) => {
    setHistory((items) =>
      [command, ...items.filter((item) => item !== command)].slice(0, HISTORY_LIMIT),
    )
    cursor.current = null
  }

  const submit = () => {
    if (run.isPending) return
    const parsed = tokenizeCommand(line)
    if (!parsed.ok) {
      setParseError(parsed.error)
      return
    }
    const [command, ...args] = parsed.tokens
    if (!command) {
      setParseError('Type a command, like GET my-key.')
      return
    }
    setParseError(null)
    remember(line.trim())
    run.mutate({ command, args, confirm: false })
  }

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'Enter') {
      event.preventDefault()
      submit()
    } else if (event.key === 'ArrowUp' && history.length > 0) {
      event.preventDefault()
      cursor.current = Math.min((cursor.current ?? -1) + 1, history.length - 1)
      setLine(history[cursor.current])
    } else if (event.key === 'ArrowDown' && cursor.current !== null) {
      event.preventDefault()
      const next = cursor.current - 1
      cursor.current = next < 0 ? null : next
      setLine(next < 0 ? '' : history[next])
    }
  }

  const labelled = run.data ? labelBinary(run.data.result) : null
  const blocked = run.error?.status === 422
  const commandName = pending?.request.command.toUpperCase() ?? ''

  return (
    <div className="space-y-4">
      <Input
        aria-label="Redis command"
        className="font-mono text-[13px]"
        placeholder='SET "my key" value'
        spellCheck={false}
        autoCapitalize="off"
        autoComplete="off"
        value={line}
        onChange={(event) => setLine(event.target.value)}
        onKeyDown={onKeyDown}
      />
      <RunBar running={run.isPending} onRun={submit} disabled={!line.trim()} label="Run command">
        <span className="text-xs text-muted-foreground">
          Up and down arrows recall earlier commands
        </span>
      </RunBar>
      {parseError && (
        <p role="alert" className="text-destructive">
          {parseError}
        </p>
      )}
      {run.error && run.error.code !== CONFIRMATION_REQUIRED && (
        <ErrorState
          error={run.error}
          title={blocked ? 'Infra Hub did not run this command' : 'The command failed'}
          hint={
            blocked
              ? 'Blocking and streaming commands such as MONITOR, SUBSCRIBE and BLPOP are not supported here.'
              : undefined
          }
        />
      )}
      {labelled && (
        <div className="space-y-2">
          {labelled.binaryCount > 0 && (
            <Badge variant="secondary">
              {labelled.binaryCount} binary {labelled.binaryCount === 1 ? 'value' : 'values'}
            </Badge>
          )}
          <JsonView value={labelled.value} label="Reply" />
        </div>
      )}
      {history.length > 0 && (
        <details className="text-muted-foreground">
          <summary className="cursor-pointer">Recent commands ({history.length})</summary>
          <ul className="mt-2 space-y-1">
            {history.map((item) => (
              <li key={item}>
                <button
                  type="button"
                  className="font-mono text-xs hover:text-foreground hover:underline"
                  onClick={() => setLine(item)}
                >
                  {item}
                </button>
              </li>
            ))}
          </ul>
        </details>
      )}
      <ConfirmDialog
        open={pending !== null}
        onOpenChange={(open) => {
          if (!open) setPending(null)
        }}
        title={`Run ${commandName}?`}
        description={pending?.message ?? ''}
        confirmLabel={`Run ${commandName}`}
        destructive
        onConfirm={() => {
          if (pending) run.mutate({ ...pending.request, confirm: true })
        }}
      />
    </div>
  )
}
