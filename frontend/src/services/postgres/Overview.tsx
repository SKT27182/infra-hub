import { useState } from 'react'
import { Plus } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { CreateNameDialog } from '@/components/service-page/CreateNameDialog'
import { ResourceTable } from '@/components/service-page/ResourceTable'
import { StatGrid } from '@/components/service-page/StatGrid'
import type { ServiceTabProps } from '@/components/service-page/ServicePage'
import { MetricStat } from '@/components/MetricStat'
import { useCreatePostgresDatabase, useDropPostgresDatabase } from '@/hooks'
import { checkDatabaseName } from '@/lib/resource-names'
import { formatBytes } from '@/lib/services-meta'

export function PostgresOverview({ info }: ServiceTabProps<'postgres'>) {
  const [creating, setCreating] = useState(false)
  const drop = useDropPostgresDatabase()
  const create = useCreatePostgresDatabase()

  return (
    <div className="space-y-6">
      <StatGrid>
        <MetricStat label="Databases" value={info.databases.length} />
        <MetricStat
          label="Active of max connections"
          value={`${info.active_connections} / ${info.max_connections}`}
        />
        <MetricStat label="Server version" value={info.version.split(' ')[0]} />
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
        ]}
        headerAction={
          <Button size="sm" onClick={() => setCreating(true)}>
            <Plus /> New database
          </Button>
        }
        emptyDescription="Create a database for a project that needs its own schema."
        emptyAction={<Button onClick={() => setCreating(true)}>New database</Button>}
        truncatedNote={info.databases_truncated ? 'Showing the first 500 databases.' : null}
      />
      <CreateNameDialog
        open={creating}
        onOpenChange={setCreating}
        title="New database"
        description="The database is created on the shared PostgreSQL server."
        label="Database name"
        submitLabel="Create database"
        check={checkDatabaseName}
        create={(name) => create.mutateAsync(name)}
      />
    </div>
  )
}
