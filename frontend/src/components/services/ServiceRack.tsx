import { ServiceRackRow, RACK_COLUMNS } from '@/components/services/ServiceRackRow'
import { Skeleton } from '@/components/ui/skeleton'
import { useServiceControls } from '@/hooks'
import type { ServiceOverview } from '@/lib/api'
import { cn } from '@/lib/utils'

function ConnectedRow({ service }: { service: ServiceOverview }) {
  return <ServiceRackRow service={service} {...useServiceControls(service)} />
}

const HEADERS = ['State', 'Service', 'Endpoint', 'Contents', 'Admin UI', 'Controls']

function RackFrame({ children }: { children: React.ReactNode }) {
  return (
    <div className="@container overflow-hidden rounded-lg border bg-card">
      <div
        aria-hidden="true"
        className={cn(
          'hidden gap-x-3 border-b bg-background/40 px-4 py-2 text-xs text-muted-foreground @min-[66rem]:grid',
          RACK_COLUMNS,
        )}
      >
        {HEADERS.map((header) => (
          <span key={header}>{header}</span>
        ))}
      </div>
      <ul aria-label="Services">{children}</ul>
    </div>
  )
}

export function ServiceRackSkeleton() {
  return (
    <RackFrame>
      {Array.from({ length: 7 }, (_, index) => (
        <li key={index} className="flex items-center gap-4 border-b px-4 py-4 last:border-b-0">
          <Skeleton className="size-2.5 rounded-full" />
          <Skeleton className="h-4 w-28" />
          <Skeleton className="h-4 w-40" />
          <Skeleton className="ml-auto h-8 w-24" />
        </li>
      ))}
    </RackFrame>
  )
}

/** The rack: one full-width unit per service. */
export function ServiceRack({ services }: { services: readonly ServiceOverview[] }) {
  return (
    <RackFrame>
      {services.map((service) => (
        <ConnectedRow key={service.name} service={service} />
      ))}
    </RackFrame>
  )
}
