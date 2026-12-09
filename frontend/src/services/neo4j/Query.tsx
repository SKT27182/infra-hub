import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { Input } from '@/components/ui/input'
import { CodeEditor } from '@/components/console/CodeEditor'
import { Field } from '@/components/console/Field'
import { RunBar } from '@/components/console/RunBar'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { DataTable } from '@/components/DataTable'
import { ErrorState } from '@/components/ErrorState'
import type { ServiceTabProps } from '@/components/service-page/ServicePage'
import { neo4jQuery, type ApiError, type Neo4jQueryResponse } from '@/lib/api'
import { isWriteCypher, labelQuery, relationshipQuery } from '@/services/neo4j/cypher'
import { parseJsonObject } from '@/lib/json-input'

type CypherResult = Extract<Neo4jQueryResponse, { action: 'run_cypher' }>
interface CypherRequest {
  cypher: string
  params: Record<string, unknown>
  limit: number
}

const STARTER = 'MATCH (n)\nRETURN labels(n) AS labels, count(*) AS count\nLIMIT 25'

export function Neo4jQuery({ info }: ServiceTabProps<'neo4j'>) {
  const [cypher, setCypher] = useState(STARTER)
  const [params, setParams] = useState('')
  const [limit, setLimit] = useState('100')
  const [confirming, setConfirming] = useState<CypherRequest | null>(null)
  const parsedParams = parseJsonObject(params, 'Parameters')
  const limitNumber = Number(limit)
  const limitError =
    Number.isInteger(limitNumber) && limitNumber >= 1 && limitNumber <= 500
      ? null
      : 'Use a whole number from 1 to 500.'

  const run = useMutation<CypherResult, ApiError, CypherRequest>({
    mutationFn: async (request) => {
      const result = await neo4jQuery({ action: 'run_cypher', params: request })
      if (result.action !== 'run_cypher') throw new Error('Unexpected response')
      return result
    },
  })

  const submit = () => {
    if (!cypher.trim() || !parsedParams.ok || limitError || run.isPending) return
    const request = { cypher, params: parsedParams.value ?? {}, limit: limitNumber }
    if (isWriteCypher(cypher)) setConfirming(request)
    else run.mutate(request)
  }

  return (
    <div className="space-y-4">
      <div className="space-y-2">
        <p className="text-muted-foreground">Start from a label or relationship type:</p>
        <ul className="flex flex-wrap gap-2">
          {info.labels.map((label) => (
            <li key={`l-${label}`}>
              <button
                type="button"
                className="rounded-md border px-2 py-0.5 font-mono text-xs hover:bg-accent"
                onClick={() => setCypher(labelQuery(label))}
              >
                :{label}
              </button>
            </li>
          ))}
          {info.relationship_types.map((type) => (
            <li key={`r-${type}`}>
              <button
                type="button"
                className="rounded-md border px-2 py-0.5 font-mono text-xs hover:bg-accent"
                onClick={() => setCypher(relationshipQuery(type))}
              >
                [:{type}]
              </button>
            </li>
          ))}
          {info.labels.length + info.relationship_types.length === 0 && (
            <li className="text-xs text-muted-foreground">
              Nothing to suggest until the graph has data.
            </li>
          )}
        </ul>
      </div>
      <CodeEditor
        label="Cypher query"
        value={cypher}
        onChange={setCypher}
        onRun={submit}
        rows={8}
      />
      <div className="grid gap-4 sm:grid-cols-[1fr_8rem]">
        <Field
          label="Parameters"
          error={parsedParams.ok ? null : parsedParams.error}
          hint='Optional JSON, like {"name": "Ada"}; use $name in the query'
        >
          <CodeEditor
            label="Parameters"
            value={params}
            onChange={setParams}
            onRun={submit}
            rows={3}
            invalid={!parsedParams.ok}
          />
        </Field>
        <Field label="Row limit" htmlFor="cypher-limit" error={limitError}>
          <Input
            id="cypher-limit"
            className="font-mono"
            value={limit}
            onChange={(e) => setLimit(e.target.value)}
          />
        </Field>
      </div>
      <RunBar
        running={run.isPending}
        onRun={submit}
        disabled={!cypher.trim() || !parsedParams.ok || Boolean(limitError)}
      />
      {run.error && <ErrorState error={run.error} title="The query failed" />}
      {run.data &&
        (run.data.count === 0 ? (
          <p>No rows returned.</p>
        ) : (
          <div className="space-y-2">
            <DataTable columns={run.data.columns} rows={run.data.result} />
            {run.data.truncated && (
              <p className="text-xs text-muted-foreground">
                Showing the first {run.data.count} rows. Raise the row limit or add LIMIT to see
                others.
              </p>
            )}
          </div>
        ))}
      <ConfirmDialog
        open={confirming !== null}
        onOpenChange={(open) => !open && setConfirming(null)}
        title="Run this query?"
        description="This query can change or delete data in the graph. Run it?"
        confirmLabel="Run query"
        destructive
        onConfirm={() => confirming && run.mutate(confirming)}
      />
    </div>
  )
}
