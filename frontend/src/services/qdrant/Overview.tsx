import { ResourceTable } from '@/components/service-page/ResourceTable'
import { StatGrid } from '@/components/service-page/StatGrid'
import type { ServiceTabProps } from '@/components/service-page/ServicePage'
import { MetricStat } from '@/components/MetricStat'
import { useDropQdrantCollection } from '@/hooks'
import { formatNumber } from '@/lib/services-meta'

const count = (value: number | null) => (value === null ? '—' : formatNumber(value))

export function QdrantOverview({ info }: ServiceTabProps<'qdrant'>) {
  const drop = useDropQdrantCollection()
  const points = info.collections.reduce((sum, collection) => sum + (collection.points ?? 0), 0)
  return (
    <div className="space-y-6">
      <StatGrid>
        <MetricStat label="Collections" value={info.total_collections} />
        <MetricStat label="Points" value={points} />
      </StatGrid>
      <ResourceTable
        title="Collections"
        noun="collection"
        dropLabel="Delete collection"
        items={info.collections}
        getName={(collection) => collection.name}
        onDrop={(name) => drop.mutate(name)}
        dropping={drop.isPending}
        columns={[
          {
            header: 'Name',
            cell: (collection) => <span className="font-mono text-[13px]">{collection.name}</span>,
          },
          {
            header: 'Points',
            align: 'right',
            cell: (collection) =>
              collection.error ? (
                <span className="text-muted-foreground">{collection.error}</span>
              ) : (
                <span className="font-mono tabular-nums">{count(collection.points ?? null)}</span>
              ),
          },
          {
            header: 'Indexed vectors',
            align: 'right',
            cell: (collection) => (
              <span className="font-mono tabular-nums">
                {count(collection.indexed_vectors ?? null)}
              </span>
            ),
          },
        ]}
        emptyDescription="Create a collection from your application and it shows up here."
        truncatedNote={info.collections_truncated ? 'Showing the first collections only.' : null}
      />
    </div>
  )
}
