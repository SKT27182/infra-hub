import { ResourceTable } from '@/components/service-page/ResourceTable'
import { StatGrid } from '@/components/service-page/StatGrid'
import type { ServiceTabProps } from '@/components/service-page/ServicePage'
import { MetricStat } from '@/components/MetricStat'
import { useDropOpenSearchIndex } from '@/hooks'
import { formatNumber } from '@/lib/services-meta'

export function OpenSearchOverview({ info }: ServiceTabProps<'opensearch'>) {
  const drop = useDropOpenSearchIndex()
  return (
    <div className="space-y-6">
      <StatGrid>
        <MetricStat label="Cluster status" value={info.cluster.status} />
        <MetricStat label="Nodes" value={info.cluster.number_of_nodes} />
        <MetricStat label="Active shards" value={info.cluster.active_shards} />
        <MetricStat
          label="Indices"
          value={info.indices.filter((index) => !index.protected).length}
        />
      </StatGrid>
      <ResourceTable
        title="Indices"
        noun="index"
        dropLabel="Delete index"
        items={info.indices}
        getName={(index) => index.name}
        isProtected={(index) => index.protected}
        onDrop={(name) => drop.mutate(name)}
        dropping={drop.isPending}
        columns={[
          {
            header: 'Name',
            cell: (index) => <span className="font-mono text-[13px]">{index.name}</span>,
          },
          {
            header: 'Documents',
            align: 'right',
            cell: (index) => (
              <span className="font-mono tabular-nums">{formatNumber(index.docs_count)}</span>
            ),
          },
          {
            header: 'Size',
            cell: (index) => (
              <span className="font-mono text-[13px]">{index.store_size ?? '—'}</span>
            ),
          },
          { header: 'Health', cell: (index) => index.health ?? index.status ?? 'unknown' },
        ]}
        emptyDescription="Index a document from your application and the index shows up here."
        truncatedNote={info.indices_truncated ? 'Showing the first indices only.' : null}
      />
    </div>
  )
}
