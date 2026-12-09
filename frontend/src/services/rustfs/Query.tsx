import { useState } from 'react'
import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { ChevronRight, File, Folder } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Sheet, SheetContent, SheetDescription, SheetTitle } from '@/components/ui/sheet'
import { Skeleton } from '@/components/ui/skeleton'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { PickSelect } from '@/components/console/PickSelect'
import { CopyField } from '@/components/CopyField'
import { ErrorState } from '@/components/ErrorState'
import type { ServiceTabProps } from '@/components/service-page/ServicePage'
import { queryKeys } from '@/hooks'
import { rustfsQuery } from '@/lib/api'
import { formatBytes, formatDateTime } from '@/lib/services-meta'

const PAGE_SIZE = 100

function breadcrumbs(prefix: string): { label: string; prefix: string }[] {
  const parts = prefix.split('/').filter(Boolean)
  return parts.map((part, index) => ({
    label: part,
    prefix: `${parts.slice(0, index + 1).join('/')}/`,
  }))
}

function ObjectDetail({
  bucket,
  name,
  onClose,
}: {
  bucket: string
  name: string | null
  onClose: () => void
}) {
  const stat = useQuery({
    queryKey: [...queryKeys.services.one('rustfs'), 'stat', bucket, name],
    queryFn: async () => {
      const result = await rustfsQuery({
        action: 'stat_object',
        params: { bucket, object_name: name ?? '' },
      })
      if (result.action !== 'stat_object') throw new Error('Unexpected response')
      return result.result
    },
    enabled: name !== null,
  })
  const facts: [string, string | undefined][] = [
    [
      'Size',
      stat.data?.size == null
        ? undefined
        : `${formatBytes(stat.data.size)} (${stat.data.size} bytes)`,
    ],
    ['Content type', stat.data?.content_type ?? undefined],
    ['ETag', stat.data?.etag ?? undefined],
    ['Last modified', stat.data ? formatDateTime(stat.data.last_modified) : undefined],
  ]
  return (
    <Sheet open={name !== null} onOpenChange={(open) => !open && onClose()}>
      <SheetContent side="right" className="gap-4 p-5">
        <SheetTitle className="text-base font-semibold">Object details</SheetTitle>
        <SheetDescription className="sr-only">Metadata for the selected object</SheetDescription>
        {name && <CopyField value={name} label="Object name" className="w-full" />}
        {stat.isLoading && <Skeleton className="h-32" />}
        {stat.error && (
          <ErrorState
            error={stat.error}
            title="Could not read this object"
            onRetry={() => void stat.refetch()}
          />
        )}
        {stat.data && (
          <dl className="space-y-3">
            {facts.map(([label, value]) => (
              <div key={label}>
                <dt className="text-xs text-muted-foreground">{label}</dt>
                <dd className="font-mono text-[13px] break-all">{value ?? '—'}</dd>
              </div>
            ))}
          </dl>
        )}
      </SheetContent>
    </Sheet>
  )
}

export function RustFSQuery({ info }: ServiceTabProps<'rustfs'>) {
  const buckets = info.buckets.map((bucket) => bucket.name)
  const [bucket, setBucket] = useState(buckets[0] ?? '')
  const [prefix, setPrefix] = useState('')
  const [selected, setSelected] = useState<string | null>(null)

  const objects = useInfiniteQuery({
    queryKey: [...queryKeys.services.one('rustfs'), 'objects', bucket, prefix],
    initialPageParam: '',
    queryFn: async ({ pageParam }) => {
      const result = await rustfsQuery({
        action: 'list_objects',
        params: { bucket, prefix, cursor: pageParam, recursive: false, limit: PAGE_SIZE },
      })
      if (result.action !== 'list_objects') throw new Error('Unexpected response')
      return result
    },
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    enabled: Boolean(bucket),
  })

  if (buckets.length === 0) return <p>There are no buckets to browse yet.</p>
  const entries = objects.data?.pages.flatMap((page) => page.result) ?? []
  const folders = entries.filter((entry) => entry.name.endsWith('/'))
  const files = entries.filter((entry) => !entry.name.endsWith('/'))
  const crumbs = breadcrumbs(prefix)

  return (
    <div className="space-y-4">
      <PickSelect
        label="Bucket"
        value={bucket}
        onChange={(value) => {
          setBucket(value)
          setPrefix('')
        }}
        options={buckets.map((value) => ({ value }))}
      />
      <nav aria-label="Folder path" className="flex flex-wrap items-center gap-1 text-sm">
        <Button variant="ghost" size="sm" onClick={() => setPrefix('')}>
          {bucket}
        </Button>
        {crumbs.map((crumb) => (
          <span key={crumb.prefix} className="flex items-center gap-1">
            <ChevronRight className="size-4 text-muted-foreground" aria-hidden="true" />
            <Button variant="ghost" size="sm" onClick={() => setPrefix(crumb.prefix)}>
              {crumb.label}
            </Button>
          </span>
        ))}
      </nav>
      {objects.isLoading && <Skeleton className="h-40" />}
      {objects.error && (
        <ErrorState
          error={objects.error}
          title="Could not list objects"
          onRetry={() => void objects.refetch()}
        />
      )}
      {objects.data &&
        (entries.length === 0 ? (
          <p>{prefix ? 'This folder is empty.' : 'This bucket is empty.'}</p>
        ) : (
          <div className="overflow-hidden rounded-lg border bg-card">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Name</TableHead>
                  <TableHead className="text-right">Size</TableHead>
                  <TableHead>Last modified</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {folders.map((folder) => (
                  <TableRow key={folder.name}>
                    <TableCell colSpan={3}>
                      <button
                        type="button"
                        className="flex items-center gap-2 font-mono text-[13px] hover:underline"
                        onClick={() => setPrefix(folder.name)}
                      >
                        <Folder className="size-4" aria-hidden="true" />
                        {folder.name.slice(prefix.length)}
                      </button>
                    </TableCell>
                  </TableRow>
                ))}
                {files.map((file) => (
                  <TableRow key={file.name}>
                    <TableCell>
                      <button
                        type="button"
                        className="flex items-center gap-2 font-mono text-[13px] hover:underline"
                        onClick={() => setSelected(file.name)}
                      >
                        <File className="size-4" aria-hidden="true" />
                        {file.name.slice(prefix.length)}
                      </button>
                    </TableCell>
                    <TableCell className="text-right font-mono text-[13px] tabular-nums">
                      {file.size == null ? '—' : formatBytes(file.size)}
                    </TableCell>
                    <TableCell>{formatDateTime(file.last_modified)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        ))}
      {objects.hasNextPage && (
        <Button
          variant="outline"
          onClick={() => void objects.fetchNextPage()}
          disabled={objects.isFetchingNextPage}
        >
          {objects.isFetchingNextPage ? 'Loading…' : 'Load more'}
        </Button>
      )}
      <ObjectDetail bucket={bucket} name={selected} onClose={() => setSelected(null)} />
    </div>
  )
}
