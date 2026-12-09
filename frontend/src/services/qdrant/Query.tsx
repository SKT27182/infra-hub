import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Switch } from '@/components/ui/switch'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { CodeEditor } from '@/components/console/CodeEditor'
import { Field } from '@/components/console/Field'
import { PickSelect } from '@/components/console/PickSelect'
import { RunBar } from '@/components/console/RunBar'
import { DataTable } from '@/components/DataTable'
import { ErrorState } from '@/components/ErrorState'
import type { ServiceTabProps } from '@/components/service-page/ServicePage'
import { qdrantQuery, type ApiError, type QdrantQueryResponse } from '@/lib/api'
import { parseVector } from '@/lib/json-input'

type Scroll = Extract<QdrantQueryResponse, { action: 'scroll' }>
type Search = Extract<QdrantQueryResponse, { action: 'search' }>

function limitError(value: string, max: number): string | null {
  const n = Number(value)
  return Number.isInteger(n) && n >= 1 && n <= max ? null : `Use a whole number from 1 to ${max}.`
}

function BrowsePoints({ collection }: { collection: string }) {
  const [limit, setLimit] = useState('10')
  const [payload, setPayload] = useState(true)
  const [vectors, setVectors] = useState(false)
  const [offset, setOffset] = useState<string | null>(null)
  const scroll = useMutation<Scroll, ApiError, string | null>({
    mutationFn: async (from) => {
      const result = await qdrantQuery({
        action: 'scroll',
        params: {
          collection,
          limit: Number(limit),
          offset: from,
          with_payload: payload,
          with_vectors: vectors,
        },
      })
      if (result.action !== 'scroll') throw new Error('Unexpected response')
      return result
    },
    onSuccess: (_result, from) => setOffset(from),
  })
  const error = limitError(limit, 100)
  const go = (from: string | null) => !error && scroll.mutate(from)
  const columns = ['id', ...(payload ? ['payload'] : []), ...(vectors ? ['vector'] : [])]

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-4">
        <Field label="Points per page" htmlFor="qdrant-limit" error={error}>
          <Input
            id="qdrant-limit"
            className="w-24 font-mono"
            value={limit}
            onChange={(e) => setLimit(e.target.value)}
          />
        </Field>
        <div className="flex items-center gap-2 pb-2">
          <Switch id="qdrant-payload" checked={payload} onCheckedChange={setPayload} />
          <Label htmlFor="qdrant-payload">With payload</Label>
        </div>
        <div className="flex items-center gap-2 pb-2">
          <Switch id="qdrant-vectors" checked={vectors} onCheckedChange={setVectors} />
          <Label htmlFor="qdrant-vectors">With vectors</Label>
        </div>
      </div>
      <RunBar
        running={scroll.isPending}
        onRun={() => go(null)}
        disabled={Boolean(error)}
        label="Browse points"
      />
      {scroll.error && <ErrorState error={scroll.error} title="Could not browse points" />}
      {scroll.data &&
        (scroll.data.result.length === 0 ? (
          <p>No points returned.</p>
        ) : (
          <div className="space-y-2">
            <DataTable
              columns={columns}
              rows={scroll.data.result.map((point) => ({
                id: point.id,
                payload: point.payload,
                vector: point.vector,
              }))}
            />
            <div className="flex gap-2">
              <Button
                variant="outline"
                size="sm"
                disabled={offset === null || scroll.isPending}
                onClick={() => go(null)}
              >
                First page
              </Button>
              <Button
                variant="outline"
                size="sm"
                disabled={!scroll.data.next_page_offset || scroll.isPending}
                onClick={() => go(scroll.data.next_page_offset)}
              >
                Next page
              </Button>
            </div>
          </div>
        ))}
    </div>
  )
}

function Similarity({ collection }: { collection: string }) {
  const [vector, setVector] = useState('')
  const [limit, setLimit] = useState('5')
  const parsed = vector.trim() ? parseVector(vector) : null
  const search = useMutation<Search, ApiError, number[]>({
    mutationFn: async (values) => {
      const result = await qdrantQuery({
        action: 'search',
        params: { collection, vector: values, limit: Number(limit), with_payload: true },
      })
      if (result.action !== 'search') throw new Error('Unexpected response')
      return result
    },
  })
  const error = limitError(limit, 100)
  const run = () => parsed?.ok && !error && search.mutate(parsed.value)

  return (
    <div className="space-y-4">
      <Field
        label="Query vector"
        error={parsed && !parsed.ok ? parsed.error : null}
        hint={
          parsed?.ok
            ? `${parsed.value.length} dimensions`
            : 'A JSON array of numbers, like [0.1, 0.2, 0.3]'
        }
      >
        <CodeEditor
          label="Query vector"
          value={vector}
          onChange={setVector}
          onRun={run}
          rows={4}
          invalid={parsed?.ok === false}
        />
      </Field>
      <Field label="Results" htmlFor="qdrant-k" error={error}>
        <Input
          id="qdrant-k"
          className="w-24 font-mono"
          value={limit}
          onChange={(e) => setLimit(e.target.value)}
        />
      </Field>
      <RunBar
        running={search.isPending}
        onRun={run}
        disabled={!parsed?.ok || Boolean(error)}
        label="Search"
      />
      {search.error && <ErrorState error={search.error} title="The search failed" />}
      {search.data &&
        (search.data.result.length === 0 ? (
          <p>No similar points found.</p>
        ) : (
          <DataTable
            columns={['id', 'score', 'payload']}
            rows={search.data.result.map((point) => ({
              id: point.id,
              score: point.score,
              payload: point.payload,
            }))}
          />
        ))}
    </div>
  )
}

export function QdrantQuery({ info }: ServiceTabProps<'qdrant'>) {
  const names = info.collections.map((collection) => collection.name)
  const [collection, setCollection] = useState(names[0] ?? '')
  if (names.length === 0) {
    return <p>There are no collections to query yet.</p>
  }
  return (
    <div className="space-y-4">
      <PickSelect
        label="Collection"
        value={collection}
        onChange={setCollection}
        options={names.map((value) => ({ value }))}
      />
      <Tabs defaultValue="browse" key={collection}>
        <TabsList>
          <TabsTrigger value="browse">Browse points</TabsTrigger>
          <TabsTrigger value="search">Similarity search</TabsTrigger>
        </TabsList>
        <TabsContent value="browse">
          <BrowsePoints collection={collection} />
        </TabsContent>
        <TabsContent value="search">
          <Similarity collection={collection} />
        </TabsContent>
      </Tabs>
    </div>
  )
}
