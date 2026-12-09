import {
  Container,
  LayoutDashboard,
  LogOut,
  Play,
  RotateCw,
  Server,
  Settings,
  Square,
  SunMoon,
} from 'lucide-react'
import {
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
} from '@/components/ui/command'
import type { ServiceAction } from '@/lib/api'
import { availableActions, type LampState } from '@/lib/service-state'
import { servicePath } from '@/lib/services-meta'

export interface PaletteService {
  name: string
  displayName: string
  state: LampState
}

interface CommandPaletteProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  services: readonly PaletteService[]
  onNavigate: (path: string) => void
  onServiceAction: (service: PaletteService, action: ServiceAction) => void
  onToggleTheme: () => void
  onSignOut: () => void
}

const ACTION_VERB: Record<ServiceAction, string> = {
  start: 'Start',
  stop: 'Stop',
  restart: 'Restart',
}
const ACTION_ICON = { start: Play, stop: Square, restart: RotateCw }

export function CommandPalette({
  open,
  onOpenChange,
  services,
  onNavigate,
  onServiceAction,
  onToggleTheme,
  onSignOut,
}: CommandPaletteProps) {
  const run = (action: () => void) => () => {
    onOpenChange(false)
    action()
  }

  return (
    <CommandDialog open={open} onOpenChange={onOpenChange}>
      <CommandInput placeholder="Jump to a page or run an action" />
      <CommandList>
        <CommandEmpty>Nothing matches. Try a service name or an action like restart.</CommandEmpty>
        <CommandGroup heading="Pages">
          <CommandItem value="Services dashboard" onSelect={run(() => onNavigate('/'))}>
            <LayoutDashboard /> Services
          </CommandItem>
          <CommandItem value="Containers" onSelect={run(() => onNavigate('/containers'))}>
            <Container /> Containers
          </CommandItem>
          <CommandItem value="Settings" onSelect={run(() => onNavigate('/settings'))}>
            <Settings /> Settings
          </CommandItem>
          {services.map((service) => (
            <CommandItem
              key={service.name}
              value={`Open ${service.displayName}`}
              onSelect={run(() => onNavigate(servicePath(service.name)))}
            >
              <Server /> Open {service.displayName}
            </CommandItem>
          ))}
        </CommandGroup>
        <CommandGroup heading="Service actions">
          {services.flatMap((service) =>
            availableActions(service.state).map((action) => {
              const Icon = ACTION_ICON[action]
              return (
                <CommandItem
                  key={`${service.name}:${action}`}
                  value={`${ACTION_VERB[action]} ${service.displayName}`}
                  onSelect={run(() => onServiceAction(service, action))}
                >
                  <Icon /> {ACTION_VERB[action]} {service.displayName}
                </CommandItem>
              )
            }),
          )}
        </CommandGroup>
        <CommandGroup heading="Preferences">
          <CommandItem value="Toggle theme dark light" onSelect={run(onToggleTheme)}>
            <SunMoon /> Toggle theme
          </CommandItem>
          <CommandItem value="Sign out" onSelect={run(onSignOut)}>
            <LogOut /> Sign out
          </CommandItem>
        </CommandGroup>
      </CommandList>
    </CommandDialog>
  )
}
