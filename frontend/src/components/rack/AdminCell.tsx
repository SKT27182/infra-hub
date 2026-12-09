import { Switch } from '@/components/ui/switch'
import { ExternalLink } from '@/components/ExternalLink'
import { StatusLamp } from '@/components/StatusLamp'
import type { ServiceOverview } from '@/lib/api'
import { adminLampState } from '@/lib/service-state'
import { BUILT_IN_CONSOLE_LABELS, adminUiLabel } from '@/lib/services-meta'

interface AdminCellProps {
  service: ServiceOverview
  adminPending: 'start' | 'stop' | null
  onAdminAction: (action: 'start' | 'stop') => void
}

/** On-demand admin UI toggle with an Open link, or the built-in console link. */
export function AdminCell({ service, adminPending, onAdminAction }: AdminCellProps) {
  const { name, display_name: displayName, status } = service
  const admin = status.admin
  const adminLabel = adminUiLabel(name)

  if (admin) {
    const running = admin.running
    return (
      <div className="flex items-center gap-2">
        <Switch
          checked={running || adminPending === 'start'}
          disabled={adminPending !== null || (!running && !status.running)}
          aria-label={adminLabel}
          title={
            !running && !status.running
              ? `Start ${displayName} first`
              : running
                ? `Stop ${adminLabel}`
                : `Start ${adminLabel}`
          }
          onCheckedChange={(checked) => onAdminAction(checked ? 'start' : 'stop')}
        />
        {running && status.admin_url && adminPending === null ? (
          <ExternalLink href={status.admin_url}>Open {adminLabel}</ExternalLink>
        ) : (
          <span className="text-muted-foreground">
            {adminPending ? (
              <StatusLamp state={adminLampState(admin, adminPending)} />
            ) : (
              `${adminLabel} ${running ? 'on' : 'off'}`
            )}
          </span>
        )}
      </div>
    )
  }
  if (status.admin_url && status.running) {
    return (
      <ExternalLink href={status.admin_url}>
        Open {BUILT_IN_CONSOLE_LABELS[name] ?? 'console'}
      </ExternalLink>
    )
  }
  return <span aria-label="No admin UI">—</span>
}
