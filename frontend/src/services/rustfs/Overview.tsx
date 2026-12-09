import { useState } from 'react'
import { Plus } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { CreateNameDialog } from '@/components/service-page/CreateNameDialog'
import { ResourceTable } from '@/components/service-page/ResourceTable'
import { StatGrid } from '@/components/service-page/StatGrid'
import type { ServiceTabProps } from '@/components/service-page/ServicePage'
import { MetricStat } from '@/components/MetricStat'
import { useCreateRustFSBucket, useDropRustFSBucket } from '@/hooks'
import { formatDateTime } from '@/lib/services-meta'
import { checkBucketName } from '@/lib/resource-names'

export function RustFSOverview({ info }: ServiceTabProps<'rustfs'>) {
  const [creating, setCreating] = useState(false)
  const drop = useDropRustFSBucket()
  const create = useCreateRustFSBucket()
  return (
    <div className="space-y-6">
      <StatGrid>
        <MetricStat label="Buckets" value={info.buckets.length} />
      </StatGrid>
      <ResourceTable
        title="Buckets"
        noun="bucket"
        dropLabel="Delete bucket"
        items={info.buckets}
        getName={(bucket) => bucket.name}
        onDrop={(name) => drop.mutate(name)}
        dropping={drop.isPending}
        columns={[
          {
            header: 'Name',
            cell: (bucket) => <span className="font-mono text-[13px]">{bucket.name}</span>,
          },
          { header: 'Created', cell: (bucket) => formatDateTime(bucket.creation_date) },
        ]}
        headerAction={
          <Button size="sm" onClick={() => setCreating(true)}>
            <Plus /> New bucket
          </Button>
        }
        emptyDescription="Create a bucket to store files for a project."
        emptyAction={<Button onClick={() => setCreating(true)}>New bucket</Button>}
        truncatedNote={info.buckets_truncated ? 'Showing the first buckets only.' : null}
      />
      <CreateNameDialog
        open={creating}
        onOpenChange={setCreating}
        title="New bucket"
        description="Bucket names follow the S3 rules: 3 to 63 lowercase letters, digits, hyphens and dots."
        label="Bucket name"
        submitLabel="Create bucket"
        check={checkBucketName}
        create={(name) => create.mutateAsync(name)}
      />
    </div>
  )
}
