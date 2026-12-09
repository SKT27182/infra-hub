import type { ComponentType, ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { Play } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { AdminCell } from '@/components/rack/AdminCell'
import { ServiceControls } from '@/components/rack/ServiceControls'
import { ConnectPanel } from '@/components/service-page/ConnectPanel'
import { LogsPanel } from '@/components/service-page/LogsPanel'
import { useTabParam } from '@/components/service-page/useTabParam'
import { CopyField } from '@/components/CopyField'
import { EmptyState } from '@/components/EmptyState'
import { ErrorState } from '@/components/ErrorState'
import { StatusLamp } from '@/components/StatusLamp'
import { useServiceControls, useServiceInfo, useServicesOverview } from '@/hooks'
import type { ServiceInfoFor, ServiceInfoName, ServiceOverview } from '@/lib/api'
import type { ConnectDetails } from '@/lib/connect'
import { serviceLampState, serviceStateLabel } from '@/lib/service-state'

export interface ServiceTabProps<N extends ServiceInfoName> {
  info: ServiceInfoFor<N>['info']
}

export interface ServiceDefinition<N extends ServiceInfoName> {
  name: N
  /** Name of the Query tab: "SQL", "Commands", "Cypher"... */
  queryLabel: string
  /** Finishes "Start <Service> to ...", shown while the service is stopped. */
  stoppedHint: string
  Overview: ComponentType<ServiceTabProps<N>>
  Query: ComponentType<ServiceTabProps<N>>
  connect: (info: ServiceInfoFor<N>['info']) => ConnectDetails
}

type TabId = 'overview' | 'query' | 'logs' | 'connect'
const TABS: readonly TabId[] = ['overview', 'query', 'logs', 'connect']

function Faceplate({ service }: { service: ServiceOverview }) {
  const controls = useServiceControls(service)
  const state = serviceLampState(service.status, controls.pending)
  return (
    <section
      aria-label={`${service.display_name} faceplate`}
      className="mb-6 grid gap-4 rounded-lg border bg-card p-4 lg:grid-cols-[1fr_auto]"
    >
      <div className="min-w-0 space-y-2">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <StatusLamp state={state} label={serviceStateLabel(service.status, state)} />
          <h1 className="text-2xl leading-8 font-semibold">{service.display_name}</h1>
          {service.version && (
            <span className="font-mono text-sm text-muted-foreground" title="Image version">
              {service.version}
            </span>
          )}
        </div>
        {service.connection_url && (
          <CopyField value={service.connection_url} label="Connection URL" />
        )}
      </div>
      <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
        <AdminCell
          service={service}
          adminPending={controls.adminPending}
          onAdminAction={controls.onAdminAction}
        />
        <div className="flex items-center gap-2">
          <ServiceControls
            service={service}
            pending={controls.pending}
            onAction={controls.onAction}
          />
        </div>
      </div>
    </section>
  )
}

function StoppedPanel({ service, hint }: { service: ServiceOverview; hint: string }) {
  const { pending, onAction } = useServiceControls(service)
  return (
    <EmptyState
      title={`${service.display_name} is not running`}
      description={`Start ${service.display_name} to ${hint}.`}
      action={
        <Button onClick={() => onAction('start')} disabled={pending !== null}>
          <Play /> Start {service.display_name}
        </Button>
      }
    />
  )
}

interface InfoGateProps<N extends ServiceInfoName> {
  service: ServiceOverview
  name: N
  hint: string
  children: (info: ServiceInfoFor<N>['info']) => ReactNode
}

/** Loads /info once the service runs; explains stopped and Docker-unavailable states. */
function InfoGate<N extends ServiceInfoName>({ service, name, hint, children }: InfoGateProps<N>) {
  const state = serviceLampState(service.status)
  const running = service.status.running
  const info = useServiceInfo(name, running)

  if (state === 'unavailable') {
    return (
      <EmptyState
        title="Docker is unavailable"
        description="Start Docker and this page will recover on its own."
      />
    )
  }
  if (!running) return <StoppedPanel service={service} hint={hint} />
  if (info.isLoading) {
    return (
      <div className="space-y-3" role="status" aria-label="Loading">
        <Skeleton className="h-20" />
        <Skeleton className="h-48" />
      </div>
    )
  }
  if (info.error || !info.data) {
    return (
      <ErrorState
        error={info.error}
        title={`Could not load ${service.display_name}`}
        onRetry={() => void info.refetch()}
      />
    )
  }
  return <>{children(info.data.info as ServiceInfoFor<N>['info'])}</>
}

/** One layout for all seven services: faceplate, then Overview, Query, Logs and Connect tabs. */
export function ServicePage<N extends ServiceInfoName>({
  definition,
}: {
  definition: ServiceDefinition<N>
}) {
  const { name, queryLabel, stoppedHint, Overview, Query, connect } = definition
  const overview = useServicesOverview()
  const [tab, setTab] = useTabParam(TABS)
  const service = overview.data?.services.find((item) => item.name === name)

  if (overview.isLoading) {
    return (
      <div role="status" aria-label="Loading" className="space-y-4">
        <Skeleton className="h-28" />
        <Skeleton className="h-64" />
      </div>
    )
  }
  if (overview.error && !service) {
    return (
      <ErrorState
        error={overview.error}
        title="Could not load this service"
        onRetry={() => void overview.refetch()}
      />
    )
  }
  if (!service) {
    return (
      <EmptyState
        title="Service not found"
        description="This service is not part of your Infra Hub."
        action={
          <Button asChild variant="outline">
            <Link to="/">Back to services</Link>
          </Button>
        }
      />
    )
  }

  const gate = (render: (info: ServiceInfoFor<N>['info']) => ReactNode) => (
    <InfoGate service={service} name={name} hint={stoppedHint}>
      {render}
    </InfoGate>
  )

  return (
    <>
      <Faceplate service={service} />
      <Tabs value={tab} onValueChange={(value) => setTab(value as TabId)}>
        <TabsList aria-label={`${service.display_name} sections`}>
          <TabsTrigger value="overview">Overview</TabsTrigger>
          <TabsTrigger value="query">{queryLabel}</TabsTrigger>
          <TabsTrigger value="logs">Logs</TabsTrigger>
          <TabsTrigger value="connect">Connect</TabsTrigger>
        </TabsList>
        <TabsContent value="overview" forceMount className="data-[state=inactive]:hidden">
          {gate((info) => (
            <Overview info={info as ServiceInfoFor<N>['info']} />
          ))}
        </TabsContent>
        <TabsContent value="query" forceMount className="data-[state=inactive]:hidden">
          {gate((info) => (
            <Query info={info as ServiceInfoFor<N>['info']} />
          ))}
        </TabsContent>
        <TabsContent value="logs">
          {serviceLampState(service.status) === 'unavailable' ? (
            <EmptyState
              title="Docker is unavailable"
              description="Start Docker to read this container's logs."
            />
          ) : (
            <LogsPanel name={name} displayName={service.display_name} />
          )}
        </TabsContent>
        <TabsContent value="connect" forceMount className="data-[state=inactive]:hidden">
          {gate((info) => (
            <ConnectPanel
              details={connect(info as ServiceInfoFor<N>['info'])}
              displayName={service.display_name}
            />
          ))}
        </TabsContent>
      </Tabs>
    </>
  )
}
