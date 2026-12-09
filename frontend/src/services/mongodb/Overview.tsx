import { ResourceTable } from '@/components/service-page/ResourceTable'
import { StatGrid } from '@/components/service-page/StatGrid'
import type { ServiceTabProps } from '@/components/service-page/ServicePage'
import { MetricStat } from '@/components/MetricStat'
import { useDropMongoDatabase } from '@/hooks'
import { formatBytes, formatNumber } from '@/lib/services-meta'

export function MongoOverview({ info }: ServiceTabProps<'mongodb'>) {
  const drop = useDropMongoDatabase()
  const userDatabases = info.databases.filter((db) => !db.protected)
  return (
    <div className="space-y-6">
      <StatGrid>
        <MetricStat label="Databases" value={userDatabases.length} />
        <MetricStat label="Collections" value={info.total_collections} />
        <MetricStat label="Server version" value={info.version} />
      </StatGrid>
      <ResourceTable
        title="Databases"
        noun="database"
        dropLabel="Drop database"
        items={info.databases}
        getName={(db) => db.name}
        isProtected={(db) => db.protected}
        onDrop={(name) => drop.mutate(name)}
        dropping={drop.isPending}
        columns={[
          {
            header: 'Name',
            cell: (db) => <span className="font-mono text-[13px]">{db.name}</span>,
          },
          { header: 'Size', cell: (db) => formatBytes(db.size) },
          {
            header: 'Collections',
            align: 'right',
            cell: (db) => (
              <span className="font-mono tabular-nums">{formatNumber(db.collections)}</span>
            ),
          },
        ]}
        emptyDescription="Databases appear here after your first write."
        truncatedNote={info.databases_truncated ? 'Showing the first databases only.' : null}
      />
    </div>
  )
}
