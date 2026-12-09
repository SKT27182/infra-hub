import { useState } from 'react'
import { Play, RotateCw, Square } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import type { ServiceAction, ServiceOverview } from '@/lib/api'
import { serviceLampState } from '@/lib/service-state'

interface ServiceControlsProps {
  service: ServiceOverview
  pending: ServiceAction | null
  onAction: (action: ServiceAction) => void
}

/** Start when stopped; Stop (confirmed) and Restart when running. */
export function ServiceControls({ service, pending, onAction }: ServiceControlsProps) {
  const [confirmStop, setConfirmStop] = useState(false)
  const { display_name: displayName, status } = service
  const disabled = pending !== null || serviceLampState(status) === 'unavailable'

  return (
    <>
      {status.running ? (
        <>
          <Button
            variant="outline"
            size="sm"
            disabled={disabled}
            onClick={() => setConfirmStop(true)}
            aria-label={`Stop ${displayName}`}
          >
            <Square /> Stop
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={disabled}
            onClick={() => onAction('restart')}
            aria-label={`Restart ${displayName}`}
          >
            <RotateCw /> Restart
          </Button>
        </>
      ) : (
        <Button
          variant="outline"
          size="sm"
          disabled={disabled}
          onClick={() => onAction('start')}
          aria-label={`Start ${displayName}`}
        >
          <Play /> Start
        </Button>
      )}
      <ConfirmDialog
        open={confirmStop}
        onOpenChange={setConfirmStop}
        title={`Stop ${displayName}?`}
        description={`Other projects that use ${displayName} may lose their connection until you start it again.`}
        confirmLabel={`Stop ${displayName}`}
        destructive
        onConfirm={() => onAction('stop')}
      />
    </>
  )
}
