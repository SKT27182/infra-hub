import { Link, useNavigate } from 'react-router-dom'
import { AdminCell } from '@/components/services/AdminCell'
import { ServiceControls } from '@/components/services/ServiceControls'
import { CopyField } from '@/components/CopyField'
import { StatusLamp } from '@/components/StatusLamp'
import type { ServiceAction, ServiceOverview } from '@/lib/api'
import { serviceLampState, serviceStateLabel } from '@/lib/service-state'
import { metricParts, servicePath } from '@/lib/services-meta'
import { cn } from '@/lib/utils'

/** Column template shared by the rack header and every rack unit (wide containers only). */
export const RACK_COLUMNS =
  '@min-[66rem]:grid-cols-[7rem_8.5rem_minmax(8rem,1fr)_7.5rem_12.5rem_11.5rem]'

interface ServiceRackRowProps {
  service: ServiceOverview
  /** The service action in flight for this row, if any. */
  pending: ServiceAction | null
  /** The admin UI action in flight for this row, if any. */
  adminPending: 'start' | 'stop' | null
  onAction: (action: ServiceAction) => void
  onAdminAction: (action: 'start' | 'stop') => void
}

function CellLabel({ children }: { children: string }) {
  return <span className="text-xs text-muted-foreground @min-[66rem]:hidden">{children}</span>
}

const INTERACTIVE = 'a,button,input,[role=switch],[role=dialog],[role=alertdialog]'

/** One rack unit: lamp, name and version, endpoint, contents, admin UI and controls. */
export function ServiceRackRow({
  service,
  pending,
  adminPending,
  onAction,
  onAdminAction,
}: ServiceRackRowProps) {
  const navigate = useNavigate()
  const { name, display_name: displayName, status, metric, version, connection_url } = service
  const state = serviceLampState(status, pending)
  const contents = metricParts(metric)

  return (
    <li
      data-service={name}
      className={cn(
        'grid cursor-pointer grid-cols-1 items-center gap-x-3 gap-y-3 border-b px-4 py-3 transition-colors last:border-b-0 hover:bg-accent/40 @min-[32rem]:grid-cols-2',
        RACK_COLUMNS,
      )}
      onClick={(event) => {
        if (!(event.target as HTMLElement).closest(INTERACTIVE)) navigate(servicePath(name))
      }}
    >
      <div className="order-2 @min-[32rem]:justify-self-end @min-[66rem]:order-none @min-[66rem]:justify-self-start">
        <StatusLamp state={state} label={serviceStateLabel(status, state)} />
      </div>

      <div className="order-1 min-w-0 @min-[66rem]:order-none">
        <Link
          to={servicePath(name)}
          className="font-medium hover:underline focus-visible:outline-2 focus-visible:outline-ring"
        >
          {displayName}
        </Link>
        {version && (
          <div className="truncate font-mono text-xs text-muted-foreground" title="Image version">
            {version}
          </div>
        )}
      </div>

      <div className="order-3 flex min-w-0 flex-col @min-[66rem]:order-none">
        <CellLabel>Endpoint</CellLabel>
        {connection_url ? (
          <CopyField value={connection_url} label="Endpoint" />
        ) : (
          <span aria-label="No endpoint">—</span>
        )}
      </div>

      <div className="order-4 flex flex-col @min-[66rem]:order-none">
        <CellLabel>Contents</CellLabel>
        {contents ? (
          <span>
            <span className="font-mono tabular-nums">{contents.value}</span> {contents.unit}
          </span>
        ) : (
          <span aria-label="Not available">—</span>
        )}
      </div>

      <div className="order-5 flex flex-col @min-[66rem]:order-none">
        <CellLabel>Admin UI</CellLabel>
        <AdminCell service={service} adminPending={adminPending} onAdminAction={onAdminAction} />
      </div>

      <div className="order-6 flex items-center gap-2 @min-[32rem]:justify-end @min-[66rem]:order-none @min-[66rem]:justify-start">
        <ServiceControls service={service} pending={pending} onAction={onAction} />
      </div>
    </li>
  )
}
