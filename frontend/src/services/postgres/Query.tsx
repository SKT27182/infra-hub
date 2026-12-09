import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { CodeEditor } from '@/components/console/CodeEditor'
import { PickSelect } from '@/components/console/PickSelect'
import { RunBar } from '@/components/console/RunBar'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { DataTable } from '@/components/DataTable'
import { ErrorState } from '@/components/ErrorState'
import type { ServiceTabProps } from '@/components/service-page/ServicePage'
import {
  postgresQuery,
  type ApiError,
  type PostgresQueryRequest,
  type PostgresQueryResponse,
} from '@/lib/api'
import { isWriteStatement } from '@/services/postgres/sql'

const STARTER = `SELECT table_schema, table_name
FROM information_schema.tables
WHERE table_schema NOT IN ('pg_catalog', 'information_schema')
ORDER BY 1, 2;`

function defaultDatabase(info: ServiceTabProps<'postgres'>['info']): string {
  const fromUrl = info.connection.url.split('/').pop() ?? ''
  const names = info.databases.map((db) => db.name)
  return names.includes(fromUrl) ? fromUrl : (names[0] ?? '')
}

export function PostgresResult({ result }: { result: PostgresQueryResponse }) {
  if (result.columns.length === 0) {
    return (
      <p>
        Statement ran in <span className="font-mono">{result.database}</span>
        {result.command && (
          <>
            : <span className="font-mono">{result.command}</span>
          </>
        )}
        .
      </p>
    )
  }
  return (
    <div className="space-y-2">
      <p className="text-muted-foreground">
        <span className="font-mono tabular-nums">{result.row_count}</span>{' '}
        {result.row_count === 1 ? 'row' : 'rows'} from{' '}
        <span className="font-mono">{result.database}</span>
      </p>
      {result.row_count === 0 ? (
        <p>No rows returned.</p>
      ) : (
        <DataTable columns={result.columns} rows={result.rows} />
      )}
      {result.truncated && (
        <p className="text-xs text-muted-foreground">
          Showing the first {result.row_count} rows
          {result.truncation_reason ? ` (${result.truncation_reason})` : ''}. Add a LIMIT or a WHERE
          clause to see specific rows.
        </p>
      )}
    </div>
  )
}

export function PostgresQuery({ info }: ServiceTabProps<'postgres'>) {
  const [database, setDatabase] = useState(() => defaultDatabase(info))
  const [sql, setSql] = useState(STARTER)
  const [confirming, setConfirming] = useState(false)
  const run = useMutation<PostgresQueryResponse, ApiError, PostgresQueryRequest>({
    mutationFn: postgresQuery,
  })

  const execute = () => run.mutate({ query: sql, database: database || null })
  const submit = () => {
    if (!sql.trim() || run.isPending) return
    if (isWriteStatement(sql)) setConfirming(true)
    else execute()
  }

  return (
    <div className="space-y-4">
      <CodeEditor label="SQL statement" value={sql} onChange={setSql} onRun={submit} rows={9} />
      <RunBar running={run.isPending} onRun={submit} disabled={!sql.trim()}>
        <PickSelect
          label="Database"
          value={database}
          onChange={setDatabase}
          options={info.databases.map((db) => ({ value: db.name }))}
        />
      </RunBar>
      {run.error && <ErrorState error={run.error} title="The statement failed" />}
      {run.data && <PostgresResult result={run.data} />}
      <ConfirmDialog
        open={confirming}
        onOpenChange={setConfirming}
        title="Run this statement?"
        description={`This statement can change data in ${database || 'the default database'}. Run it?`}
        confirmLabel="Run statement"
        destructive
        onConfirm={execute}
      />
    </div>
  )
}
