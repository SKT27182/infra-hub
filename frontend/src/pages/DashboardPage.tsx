import { ErrorState } from '@/components/ErrorState'
import { PageHeader } from '@/components/PageHeader'
import { ServiceRack, ServiceRackSkeleton } from '@/components/services/ServiceRack'
import { useServicesOverview } from '@/hooks'
import { describeError } from '@/lib/api-error'
import { serviceLampState, summarizeServices } from '@/lib/service-state'

const DOCKER_DOWN = 'Docker is unavailable — start Docker and this page will recover.'

export function DashboardPage() {
  const { data, error, isLoading, refetch } = useServicesOverview()

  const dockerDown = error !== null && describeError(error).status === 503
  const summary = data
    ? summarizeServices(
        data.services.map((service) => ({
          displayName: service.display_name,
          state: serviceLampState(service.status),
        })),
      )
    : dockerDown
      ? DOCKER_DOWN
      : undefined

  return (
    <>
      <PageHeader
        title="Services"
        description={
          <p aria-live="polite">{summary ?? (isLoading ? 'Checking your services…' : undefined)}</p>
        }
      />
      {isLoading && <ServiceRackSkeleton />}
      {data && <ServiceRack services={data.services} />}
      {error && !data && (
        <ErrorState
          error={error}
          title="Could not load services"
          hint={dockerDown ? 'Start Docker; this page retries every few seconds.' : undefined}
          onRetry={() => void refetch()}
        />
      )}
    </>
  )
}
