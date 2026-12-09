import { useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { CodeEditor } from '@/components/console/CodeEditor'
import { Field } from '@/components/console/Field'
import { PickSelect } from '@/components/console/PickSelect'
import { RunBar } from '@/components/console/RunBar'
import { ErrorState } from '@/components/ErrorState'
import { JsonView } from '@/components/JsonView'
import type { ServiceTabProps } from '@/components/service-page/ServicePage'
import { mongodbQuery, type ApiError, type MongoQueryRequest } from '@/lib/api'
import { parseJsonObject } from '@/lib/json-input'
import {
  canGoNext,
  canGoPrevious,
  goNext,
  goPrevious,
  initialPage,
  reset,
  withResult,
  type PageState,
} from '@/services/mongodb/paging'
import { queryKeys } from '@/hooks'

type FindRequest = Extract<MongoQueryRequest, { action: 'find' }>
type FindResult = {
  documents: Record<string, unknown>[]
  offset: number
  nextOffset: number | null
}

function parseSort(
  text: string,
): { ok: true; value: Record<string, 1 | -1> | null } | { ok: false; error: string } {
  const parsed = parseJsonObject(text, 'Sort')
  if (!parsed.ok) return parsed
  if (!parsed.value) return { ok: true, value: null }
  const entries = Object.entries(parsed.value)
  if (!entries.every(([, direction]) => direction === 1 || direction === -1)) {
    return { ok: false, error: 'Sort directions must be 1 (ascending) or -1 (descending).' }
  }
  return { ok: true, value: Object.fromEntries(entries) as Record<string, 1 | -1> }
}

function documentLabel(doc: Record<string, unknown>, position: number): string {
  const id = doc._id
  return `#${position} ${typeof id === 'string' ? id : JSON.stringify(id ?? '')}`
}

export function MongoQuery({ info }: ServiceTabProps<'mongodb'>) {
  const databases = info.databases.map((db) => db.name)
  const [database, setDatabase] = useState(
    () =>
      databases.find((name) => !info.databases.find((db) => db.name === name)?.protected) ??
      databases[0] ??
      '',
  )
  const [picked, setCollection] = useState('')
  const [filter, setFilter] = useState('{}')
  const [projection, setProjection] = useState('')
  const [sort, setSort] = useState('')
  const [limit, setLimit] = useState('20')
  const [page, setPage] = useState<PageState>(initialPage())
  const [inputError, setInputError] = useState<string | null>(null)
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({})

  const collections = useQuery({
    queryKey: [...queryKeys.services.one('mongodb'), 'collections', database],
    queryFn: async () => {
      const result = await mongodbQuery({ action: 'list_collections', params: { database } })
      return result.action === 'list_collections' ? result.result : []
    },
    enabled: Boolean(database),
  })
  const collection = collections.data?.includes(picked) ? picked : (collections.data?.[0] ?? '')

  const find = useMutation<FindResult, ApiError, FindRequest>({
    mutationFn: async (request) => {
      const result = await mongodbQuery(request)
      if (result.action !== 'find') throw new Error('Unexpected response')
      return { documents: result.result, offset: result.offset, nextOffset: result.next_offset }
    },
  })
  const count = useMutation<number, ApiError, void>({
    mutationFn: async () => {
      const parsed = parseJsonObject(filter, 'Filter')
      const result = await mongodbQuery({
        action: 'count',
        params: { database, collection, filter: parsed.ok ? (parsed.value ?? {}) : {} },
      })
      return result.action === 'count' ? result.result : 0
    },
  })

  const runFind = (nextPage: PageState) => {
    const errors: Record<string, string> = {}
    const parsedFilter = parseJsonObject(filter, 'Filter')
    const parsedProjection = parseJsonObject(projection, 'Projection')
    const parsedSort = parseSort(sort)
    if (!parsedFilter.ok) errors.filter = parsedFilter.error
    if (!parsedProjection.ok) errors.projection = parsedProjection.error
    if (!parsedSort.ok) errors.sort = parsedSort.error
    const limitNumber = Number(limit)
    if (!Number.isInteger(limitNumber) || limitNumber < 1 || limitNumber > 500) {
      errors.limit = 'Use a whole number from 1 to 500.'
    }
    setFieldErrors(errors)
    if (
      Object.keys(errors).length > 0 ||
      !parsedFilter.ok ||
      !parsedProjection.ok ||
      !parsedSort.ok
    )
      return
    setInputError(null)
    const state: PageState = { ...nextPage, limit: limitNumber }
    setPage(state)
    find.mutate(
      {
        action: 'find',
        params: {
          database,
          collection,
          filter: parsedFilter.value ?? {},
          projection: parsedProjection.value,
          sort: parsedSort.value,
          limit: state.limit,
          offset: state.offset,
        },
      },
      { onSuccess: (result) => setPage((current) => withResult(current, result.nextOffset)) },
    )
  }

  const ready = Boolean(database && collection)
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Database">
          <PickSelect
            label="Database"
            value={database}
            onChange={(value) => {
              setDatabase(value)
              setCollection('')
            }}
            options={databases.map((value) => ({ value }))}
          />
        </Field>
        <Field label="Collection">
          <PickSelect
            label="Collection"
            value={collection}
            onChange={setCollection}
            options={(collections.data ?? []).map((value) => ({ value }))}
            placeholder={collections.isLoading ? 'Loading…' : 'No collections'}
            disabled={!collections.data?.length}
          />
        </Field>
        <Field label="Limit" htmlFor="mongo-limit" error={fieldErrors.limit}>
          <Input
            id="mongo-limit"
            inputMode="numeric"
            className="w-24 font-mono"
            value={limit}
            onChange={(event) => setLimit(event.target.value)}
          />
        </Field>
      </div>
      {collections.error && (
        <ErrorState
          error={collections.error}
          title="Could not list collections"
          onRetry={() => void collections.refetch()}
        />
      )}
      <div className="grid gap-4 lg:grid-cols-3">
        <Field label="Filter" error={fieldErrors.filter}>
          <CodeEditor
            label="Filter"
            value={filter}
            onChange={setFilter}
            onRun={() => runFind(reset(page))}
            rows={5}
            invalid={Boolean(fieldErrors.filter)}
          />
        </Field>
        <Field label="Projection" error={fieldErrors.projection} hint='Optional, like {"name": 1}'>
          <CodeEditor
            label="Projection"
            value={projection}
            onChange={setProjection}
            onRun={() => runFind(reset(page))}
            rows={5}
            invalid={Boolean(fieldErrors.projection)}
          />
        </Field>
        <Field label="Sort" error={fieldErrors.sort} hint='Optional, like {"created": -1}'>
          <CodeEditor
            label="Sort"
            value={sort}
            onChange={setSort}
            onRun={() => runFind(reset(page))}
            rows={5}
            invalid={Boolean(fieldErrors.sort)}
          />
        </Field>
      </div>
      <RunBar
        running={find.isPending}
        onRun={() => runFind(reset(page))}
        disabled={!ready}
        label="Find"
      >
        <Button
          variant="outline"
          onClick={() => count.mutate()}
          disabled={!ready || count.isPending}
        >
          {count.isPending ? 'Counting…' : 'Count'}
        </Button>
        {count.data !== undefined && (
          <span>
            <span className="font-mono tabular-nums">{count.data}</span> matching documents
          </span>
        )}
      </RunBar>
      {inputError && (
        <p role="alert" className="text-destructive">
          {inputError}
        </p>
      )}
      {find.error && <ErrorState error={find.error} title="The query failed" />}
      {count.error && <ErrorState error={count.error} title="The count failed" />}
      {find.data && (
        <div className="space-y-2">
          {find.data.documents.length === 0 ? (
            <p>No documents returned.</p>
          ) : (
            <>
              <p className="text-muted-foreground">
                Showing <span className="font-mono tabular-nums">{page.offset + 1}</span> to{' '}
                <span className="font-mono tabular-nums">
                  {page.offset + find.data.documents.length}
                </span>
              </p>
              <div className="space-y-2">
                {find.data.documents.map((doc, index) => (
                  <JsonView
                    key={`${page.offset}-${index}`}
                    value={doc}
                    label={documentLabel(doc, page.offset + index + 1)}
                    defaultOpen={false}
                  />
                ))}
              </div>
            </>
          )}
          <div className="flex gap-2">
            <Button
              variant="outline"
              size="sm"
              disabled={!canGoPrevious(page) || find.isPending}
              onClick={() => runFind(goPrevious(page))}
            >
              Previous
            </Button>
            <Button
              variant="outline"
              size="sm"
              disabled={!canGoNext(page) || find.isPending}
              onClick={() => runFind(goNext(page))}
            >
              Next
            </Button>
          </div>
        </div>
      )}
    </div>
  )
}
