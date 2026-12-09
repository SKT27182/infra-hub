import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { CommandPalette, type PaletteService } from '@/components/CommandPalette'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { useTheme } from '@/components/theme-provider'
import { useAuth } from '@/context/AuthContext'
import { useServiceAction, useServicesOverview } from '@/hooks'
import type { ServiceAction } from '@/lib/api'
import { serviceLampState } from '@/lib/service-state'

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
}

/** Wires the palette to routing, theme, auth and service actions; owns Ctrl/Cmd+K. */
export function CommandPaletteHost({ open, onOpenChange }: Props) {
  const navigate = useNavigate()
  const { resolvedTheme, setTheme } = useTheme()
  const { logout } = useAuth()
  const overview = useServicesOverview()
  const action = useServiceAction()
  const [stopTarget, setStopTarget] = useState<PaletteService | null>(null)

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key.toLowerCase() === 'k' && (event.metaKey || event.ctrlKey)) {
        event.preventDefault()
        onOpenChange(!open)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [open, onOpenChange])

  const services = useMemo<PaletteService[]>(
    () =>
      (overview.data?.services ?? []).map((service) => ({
        name: service.name,
        displayName: service.display_name,
        state: serviceLampState(service.status),
      })),
    [overview.data],
  )

  const runAction = (service: PaletteService, next: ServiceAction) => {
    if (next === 'stop') {
      setStopTarget(service)
      return
    }
    action.mutate({ name: service.name, displayName: service.displayName, action: next })
  }

  return (
    <>
      <CommandPalette
        open={open}
        onOpenChange={onOpenChange}
        services={services}
        onNavigate={(path) => navigate(path)}
        onServiceAction={runAction}
        onToggleTheme={() => setTheme(resolvedTheme === 'dark' ? 'light' : 'dark')}
        onSignOut={() => void logout()}
      />
      <ConfirmDialog
        open={stopTarget !== null}
        onOpenChange={(next) => {
          if (!next) setStopTarget(null)
        }}
        title={`Stop ${stopTarget?.displayName ?? 'service'}?`}
        description="Other projects that use this service may lose their connection."
        confirmLabel={`Stop ${stopTarget?.displayName ?? 'service'}`}
        destructive
        onConfirm={() => {
          if (stopTarget) {
            action.mutate({
              name: stopTarget.name,
              displayName: stopTarget.displayName,
              action: 'stop',
            })
          }
        }}
      />
    </>
  )
}
