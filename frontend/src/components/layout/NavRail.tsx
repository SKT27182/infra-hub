import type { ReactNode } from 'react'
import { NavLink } from 'react-router-dom'
import {
  Container,
  LayoutDashboard,
  LogOut,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  Settings,
  Server,
} from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { StatusLamp } from '@/components/StatusLamp'
import { useAuth } from '@/context/AuthContext'
import { useServicesOverview } from '@/hooks'
import { serviceLampState, serviceStateLabel } from '@/lib/service-state'
import { servicePath } from '@/lib/services-meta'
import { userDisplayName } from '@/lib/display'
import { cn } from '@/lib/utils'

interface NavRailProps {
  collapsed?: boolean
  onToggleCollapse?: () => void
  onNavigate?: () => void
  onOpenPalette: () => void
  className?: string
}

function railLink(collapsed: boolean) {
  return ({ isActive }: { isActive: boolean }) =>
    cn(
      'flex items-center rounded-md text-sm transition-colors',
      collapsed ? 'justify-center p-2.5' : 'gap-3 px-3 py-1.5',
      isActive
        ? 'bg-accent font-medium text-foreground'
        : 'text-muted-foreground hover:bg-accent hover:text-foreground',
    )
}

function RailItem({
  to,
  end,
  collapsed,
  onNavigate,
  label,
  children,
}: {
  to: string
  end?: boolean
  collapsed: boolean
  onNavigate?: () => void
  label: string
  children: ReactNode
}) {
  return (
    <NavLink
      to={to}
      end={end}
      onClick={onNavigate}
      title={collapsed ? label : undefined}
      aria-label={collapsed ? label : undefined}
      className={railLink(collapsed)}
    >
      {children}
    </NavLink>
  )
}

/** Left rail: pages plus a live status board of every service. */
export function NavRail({
  collapsed = false,
  onToggleCollapse,
  onNavigate,
  onOpenPalette,
  className,
}: NavRailProps) {
  const { logout, user } = useAuth()
  const overview = useServicesOverview()
  const icon = 'size-4 shrink-0'

  return (
    <nav aria-label="Main" className={cn('flex h-full flex-col border-r bg-card', className)}>
      <div
        className={cn(
          'flex h-14 shrink-0 items-center border-b',
          collapsed ? 'justify-center px-2' : 'justify-between px-4',
        )}
      >
        <NavLink
          to="/"
          onClick={onNavigate}
          className="flex min-w-0 items-center gap-2 font-semibold"
        >
          <Server className="size-5 shrink-0 text-primary" aria-hidden="true" />
          {!collapsed && <span className="truncate">Infra Hub</span>}
        </NavLink>
        {onToggleCollapse && !collapsed && (
          <Button
            variant="ghost"
            size="icon-sm"
            onClick={onToggleCollapse}
            aria-label="Collapse navigation"
          >
            <PanelLeftClose />
          </Button>
        )}
      </div>

      <div className="flex-1 space-y-4 overflow-y-auto p-2">
        {onToggleCollapse && collapsed && (
          <Button
            variant="ghost"
            size="icon"
            className="mx-auto flex"
            onClick={onToggleCollapse}
            aria-label="Expand navigation"
          >
            <PanelLeftOpen />
          </Button>
        )}
        <Button
          variant="outline"
          size={collapsed ? 'icon' : 'sm'}
          className={cn(collapsed ? 'mx-auto flex' : 'w-full justify-start text-muted-foreground')}
          onClick={() => {
            onNavigate?.()
            onOpenPalette()
          }}
          aria-label="Open command palette"
        >
          <Search />
          {!collapsed && (
            <>
              <span className="flex-1 text-left">Search</span>
              <kbd className="font-mono text-xs">Ctrl K</kbd>
            </>
          )}
        </Button>

        <div className="space-y-1">
          <RailItem to="/" end collapsed={collapsed} onNavigate={onNavigate} label="Services">
            <LayoutDashboard className={icon} />
            {!collapsed && 'Services'}
          </RailItem>
          <RailItem
            to="/containers"
            collapsed={collapsed}
            onNavigate={onNavigate}
            label="Containers"
          >
            <Container className={icon} />
            {!collapsed && 'Containers'}
          </RailItem>
        </div>

        <div className="space-y-1">
          {!collapsed && <p className="px-3 pb-1 text-xs text-muted-foreground">Services</p>}
          {overview.isLoading &&
            Array.from({ length: 7 }, (_, index) => <Skeleton key={index} className="mx-3 h-5" />)}
          {overview.data?.services.map(({ name, display_name, status }) => {
            const state = serviceLampState(status)
            const text = serviceStateLabel(status, state)
            return (
              <RailItem
                key={name}
                to={servicePath(name)}
                collapsed={collapsed}
                onNavigate={onNavigate}
                label={`${display_name}, ${text}`}
              >
                <StatusLamp state={state} label={text} showLabel={false} />
                {!collapsed && <span className="truncate">{display_name}</span>}
              </RailItem>
            )
          })}
          {overview.isError && !collapsed && (
            <p className="px-3 text-xs text-muted-foreground">Status unavailable</p>
          )}
        </div>
      </div>

      <div className="shrink-0 space-y-1 border-t p-2">
        <RailItem to="/settings" collapsed={collapsed} onNavigate={onNavigate} label="Settings">
          <Settings className={icon} />
          {!collapsed && 'Settings'}
        </RailItem>
        <Button
          variant="ghost"
          size={collapsed ? 'icon' : 'sm'}
          className={cn(
            'text-muted-foreground',
            collapsed ? 'mx-auto flex' : 'w-full justify-start px-3',
          )}
          onClick={() => void logout()}
          aria-label="Sign out"
        >
          <LogOut />
          {!collapsed && (
            <span className="truncate">Sign out{user ? ` (${userDisplayName(user)})` : ''}</span>
          )}
        </Button>
      </div>
    </nav>
  )
}
