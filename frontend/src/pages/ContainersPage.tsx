import { Play, RotateCw, Square } from 'lucide-react'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { EmptyState } from '@/components/EmptyState'
import { ErrorState } from '@/components/ErrorState'
import { PageHeader } from '@/components/PageHeader'
import { StatusLamp } from '@/components/StatusLamp'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { useContainerAction, useContainersHealth, useInfraContainers } from '@/hooks'
import { describeError } from '@/lib/api-error'
import type { ContainerSummary, ServiceAction } from '@/lib/api'
import { containerLampState } from '@/lib/service-state'
import { useState } from 'react'

const COMPOSE_SERVICE = 'com.docker.compose.service'
const ADMIN_COMPOSE_SERVICES = ['pgadmin', 'redisinsight', 'mongo-express', 'opensearch-dashboards']

interface ContainerTableProps {
  title: string
  containers: ContainerSummary[]
  healthyIds: ReadonlySet<string>
  pendingId: string | null
  onAction: (container: ContainerSummary, action: ServiceAction) => void
  onStop: (container: ContainerSummary) => void
  onDemand?: boolean
}

function ContainerTable({
  title,
  containers,
  healthyIds,
  pendingId,
  onAction,
  onStop,
  onDemand = false,
}: ContainerTableProps) {
  return (
    <section aria-labelledby={`group-${title}`} className="space-y-2">
      <h2 id={`group-${title}`} className="text-base font-semibold">
        {title}
      </h2>
      <div className="overflow-hidden rounded-lg border bg-card">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Name</TableHead>
              <TableHead>Service</TableHead>
              <TableHead>Image</TableHead>
              <TableHead>State</TableHead>
              <TableHead>Ports</TableHead>
              <TableHead className="text-right">Controls</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {containers.map((container) => {
              const running = container.state === 'running'
              const lamp = containerLampState({
                running,
                healthy: healthyIds.has(container.id),
                status: container.state,
              })
              const state = onDemand && lamp === 'stopped' ? 'on-demand' : lamp
              const busy = pendingId === container.id
              return (
                <TableRow key={container.id}>
                  <TableCell className="font-mono text-[13px]">{container.name}</TableCell>
                  <TableCell>{container.labels[COMPOSE_SERVICE] ?? '—'}</TableCell>
                  <TableCell
                    className="max-w-48 truncate font-mono text-[13px]"
                    title={container.image}
                  >
                    {container.image.split('@')[0]}
                  </TableCell>
                  <TableCell>
                    <StatusLamp
                      state={busy ? 'restarting' : state}
                      label={busy ? 'Working' : state === 'on-demand' ? 'Not running' : undefined}
                    />
                  </TableCell>
                  <TableCell className="font-mono text-[13px]">
                    {container.published.length
                      ? container.published.map((port) => (
                          <div key={`${port.host_ip}:${port.host_port}/${port.protocol}`}>
                            {`${port.host_ip}:${port.host_port} → ${port.container_port}`}
                          </div>
                        ))
                      : '—'}
                  </TableCell>
                  <TableCell className="text-right">
                    <div className="flex justify-end gap-2">
                      {running ? (
                        <>
                          <Button
                            variant="outline"
                            size="sm"
                            disabled={busy}
                            aria-label={`Stop ${container.name}`}
                            onClick={() => onStop(container)}
                          >
                            <Square /> Stop
                          </Button>
                          <Button
                            variant="outline"
                            size="sm"
                            disabled={busy}
                            aria-label={`Restart ${container.name}`}
                            onClick={() => onAction(container, 'restart')}
                          >
                            <RotateCw /> Restart
                          </Button>
                        </>
                      ) : (
                        <Button
                          variant="outline"
                          size="sm"
                          disabled={busy}
                          aria-label={`Start ${container.name}`}
                          onClick={() => onAction(container, 'start')}
                        >
                          <Play /> Start
                        </Button>
                      )}
                    </div>
                  </TableCell>
                </TableRow>
              )
            })}
          </TableBody>
        </Table>
      </div>
    </section>
  )
}

export function ContainersPage() {
  const containers = useInfraContainers()
  const health = useContainersHealth()
  const action = useContainerAction()
  const [stopTarget, setStopTarget] = useState<ContainerSummary | null>(null)

  const run = (container: ContainerSummary, next: ServiceAction) =>
    action.mutate({ id: container.id, name: container.name, action: next })

  if (containers.isLoading) {
    return (
      <>
        <PageHeader title="Containers" description="Checking Docker…" />
        <div className="space-y-2" aria-hidden="true">
          {Array.from({ length: 6 }, (_, index) => (
            <Skeleton key={index} className="h-10" />
          ))}
        </div>
      </>
    )
  }

  if (containers.error) {
    const dockerDown = describeError(containers.error).status === 503
    return (
      <>
        <PageHeader
          title="Containers"
          description={dockerDown ? 'Docker is unavailable.' : undefined}
        />
        <ErrorState
          error={containers.error}
          title={dockerDown ? 'Docker is unavailable' : 'Could not load containers'}
          hint={dockerDown ? 'Start Docker; this page retries every few seconds.' : undefined}
          onRetry={() => void containers.refetch()}
        />
      </>
    )
  }

  const all = containers.data ?? []
  const onDemandIds = new Set(health.data?.on_demand.map((item) => item.id))
  const isOnDemand = (container: ContainerSummary) =>
    onDemandIds.has(container.id) ||
    ADMIN_COMPOSE_SERVICES.includes(container.labels[COMPOSE_SERVICE] ?? '')
  const healthyIds = new Set(
    [...(health.data?.containers ?? []), ...(health.data?.on_demand ?? [])]
      .filter((item) => item.healthy)
      .map((item) => item.id),
  )
  const core = all.filter((container) => !isOnDemand(container))
  const onDemand = all.filter(isOnDemand)
  const pendingId = action.isPending ? action.variables.id : null
  const runningCount = core.filter((container) => container.state === 'running').length

  return (
    <>
      <PageHeader
        title="Containers"
        description={`${runningCount} of ${core.length} service containers running.`}
      />
      {all.length === 0 ? (
        <EmptyState
          title="No Infra Hub containers found"
          description="Run make up to create the data services, then reload this page."
        />
      ) : (
        <div className="space-y-8">
          {core.length > 0 && (
            <ContainerTable
              title="Service containers"
              containers={core}
              healthyIds={healthyIds}
              pendingId={pendingId}
              onAction={run}
              onStop={setStopTarget}
            />
          )}
          {onDemand.length > 0 && (
            <ContainerTable
              title="On-demand admin UIs"
              containers={onDemand}
              healthyIds={healthyIds}
              pendingId={pendingId}
              onAction={run}
              onStop={setStopTarget}
              onDemand
            />
          )}
        </div>
      )}
      <ConfirmDialog
        open={stopTarget !== null}
        onOpenChange={(open) => {
          if (!open) setStopTarget(null)
        }}
        title={`Stop ${stopTarget?.name ?? 'container'}?`}
        description="Anything using this container loses its connection until you start it again."
        confirmLabel={`Stop ${stopTarget?.name ?? 'container'}`}
        destructive
        onConfirm={() => {
          if (stopTarget) run(stopTarget, 'stop')
        }}
      />
    </>
  )
}
