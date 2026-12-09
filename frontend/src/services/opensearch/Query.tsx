import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { Badge } from '@/components/ui/badge'
import { Input } from '@/components/ui/input'
import { CodeEditor } from '@/components/console/CodeEditor'
import { Field } from '@/components/console/Field'
import { PickSelect } from '@/components/console/PickSelect'
import { RunBar } from '@/components/console/RunBar'
import { DataTable } from '@/components/DataTable'
import { ErrorState } from '@/components/ErrorState'
import { JsonView } from '@/components/JsonView'
import type { ServiceTabProps } from '@/components/service-page/ServicePage'
import {
  opensearchQuery,
  type ApiError,
  type OpenSearchQueryRequest,
  type OpenSearchQueryResponse,
} from '@/lib/api'
import { parseJsonObject, parseVector } from '@/lib/json-input'

type Mode = 'text' | 'dsl' | 'vector' | 'suggest'
const MODES: { value: Mode; label: string }[] = [
  { value: 'text', label: 'Text search' },
  { value: 'dsl', label: 'Query DSL' },
  { value: 'vector', label: 'Vector search' },
  { value: 'suggest', label: 'Suggestions' },
]

type Hits = Extract<OpenSearchQueryResponse, { action: 'search' | 'knn_search' }>
type Suggest = Extract<OpenSearchQueryResponse, { action: 'suggest' }>
type Outcome = Hits | Suggest

function totalHits(total: unknown): string {
  if (typeof total === 'number') return String(total)
  if (total && typeof total === 'object' && 'value' in total)
    return String((total as { value: unknown }).value)
  return '—'
}

/** Suggestion option texts from OpenSearch's `{name: [{options: [{text}]}]}` shape. */
function suggestionTexts(result: Suggest['result']): string[] {
  const texts: string[] = []
  for (const entries of Object.values(result)) {
    if (!Array.isArray(entries)) continue
    for (const entry of entries as { options?: { text?: unknown }[] }[]) {
      for (const option of entry.options ?? []) {
        if (typeof option.text === 'string') texts.push(option.text)
      }
    }
  }
  return texts
}

function intError(value: string, max: number): string | null {
  const n = Number(value)
  return Number.isInteger(n) && n >= 1 && n <= max ? null : `Use a whole number from 1 to ${max}.`
}

export function OpenSearchQuery({ info }: ServiceTabProps<'opensearch'>) {
  const indices = info.indices.filter((index) => !index.protected).map((index) => index.name)
  const [index, setIndex] = useState(indices[0] ?? '')
  const [mode, setMode] = useState<Mode>('text')
  const [text, setText] = useState('')
  const [field, setField] = useState('content')
  const [dsl, setDsl] = useState('{\n  "query": {\n    "match_all": {}\n  }\n}')
  const [vector, setVector] = useState('')
  const [size, setSize] = useState('10')
  const [localError, setLocalError] = useState<string | null>(null)

  const run = useMutation<Outcome, ApiError, OpenSearchQueryRequest>({
    mutationFn: async (request) => {
      const result = await opensearchQuery(request)
      if (
        result.action === 'search' ||
        result.action === 'knn_search' ||
        result.action === 'suggest'
      )
        return result
      throw new Error('Unexpected response')
    },
  })

  const sizeError = intError(size, 100)
  const parsedVector = mode === 'vector' && vector.trim() ? parseVector(vector) : null

  const submit = () => {
    setLocalError(null)
    if (!index || sizeError || run.isPending) return
    const n = Number(size)
    if (mode === 'text') {
      if (!text.trim()) return setLocalError('Type the words to search for.')
      run.mutate({ action: 'search', params: { index, query: text, field, size: n } })
    } else if (mode === 'dsl') {
      const body = parseJsonObject(dsl, 'Query DSL')
      if (!body.ok) return setLocalError(body.error)
      if (!body.value) return setLocalError('Enter a Query DSL body.')
      run.mutate({ action: 'search', params: { index, field, body: body.value, size: n } })
    } else if (mode === 'vector') {
      const parsed = parseVector(vector)
      if (!parsed.ok) return setLocalError(parsed.error)
      run.mutate({ action: 'knn_search', params: { index, field, vector: parsed.value, k: n } })
    } else {
      if (!text.trim()) return setLocalError('Type the text to complete.')
      run.mutate({ action: 'suggest', params: { index, text, field, size: n } })
    }
  }

  if (indices.length === 0) return <p>There are no indices to search yet.</p>

  const data = run.data
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <PickSelect
          label="Index"
          value={index}
          onChange={setIndex}
          options={indices.map((value) => ({ value }))}
        />
        <PickSelect
          label="Search mode"
          value={mode}
          onChange={(value) => setMode(value as Mode)}
          options={MODES}
        />
        <Field
          label={mode === 'vector' ? 'Neighbours (k)' : 'Results'}
          htmlFor="os-size"
          error={sizeError}
        >
          <Input
            id="os-size"
            className="w-24 font-mono"
            value={size}
            onChange={(e) => setSize(e.target.value)}
          />
        </Field>
      </div>
      {mode !== 'dsl' && (
        <Field label="Field" htmlFor="os-field">
          <Input
            id="os-field"
            className="max-w-xs font-mono"
            value={field}
            onChange={(e) => setField(e.target.value)}
          />
        </Field>
      )}
      {(mode === 'text' || mode === 'suggest') && (
        <Field label={mode === 'text' ? 'Search for' : 'Complete text'} htmlFor="os-text">
          <Input
            id="os-text"
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && submit()}
          />
        </Field>
      )}
      {mode === 'dsl' && (
        <Field label="Query DSL">
          <CodeEditor label="Query DSL" value={dsl} onChange={setDsl} onRun={submit} rows={9} />
        </Field>
      )}
      {mode === 'vector' && (
        <Field
          label="Query vector"
          error={parsedVector && !parsedVector.ok ? parsedVector.error : null}
          hint={
            parsedVector?.ok ? `${parsedVector.value.length} dimensions` : 'A JSON array of numbers'
          }
        >
          <CodeEditor
            label="Query vector"
            value={vector}
            onChange={setVector}
            onRun={submit}
            rows={4}
          />
        </Field>
      )}
      <RunBar running={run.isPending} onRun={submit} disabled={Boolean(sizeError)} label="Search" />
      {localError && (
        <p role="alert" className="text-destructive">
          {localError}
        </p>
      )}
      {run.error && <ErrorState error={run.error} title="The search failed" />}
      {data && data.action !== 'suggest' && (
        <div className="space-y-2">
          <p className="text-muted-foreground">
            <span className="font-mono tabular-nums">{totalHits(data.total)}</span> total hits,
            showing <span className="font-mono tabular-nums">{data.count}</span>
          </p>
          {data.count === 0 ? (
            <p>No hits returned.</p>
          ) : (
            <DataTable
              columns={['id', 'score', 'source']}
              rows={data.result.map((hit) => ({
                id: hit._id,
                score: hit._score,
                source: hit._source,
              }))}
            />
          )}
        </div>
      )}
      {data && data.action === 'suggest' && (
        <div className="space-y-2">
          {suggestionTexts(data.result).length === 0 ? (
            <p>No suggestions returned.</p>
          ) : (
            <ul className="flex flex-wrap gap-2">
              {suggestionTexts(data.result).map((suggestion) => (
                <li key={suggestion}>
                  <Badge variant="secondary">{suggestion}</Badge>
                </li>
              ))}
            </ul>
          )}
          <JsonView value={data.result} label="Raw response" defaultOpen={false} />
        </div>
      )}
    </div>
  )
}
