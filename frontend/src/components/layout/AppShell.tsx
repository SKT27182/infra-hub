import { Suspense, useCallback, useEffect, useState } from 'react'
import { Outlet } from 'react-router-dom'
import { Menu, Search } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Sheet, SheetContent, SheetDescription, SheetTitle } from '@/components/ui/sheet'
import { Skeleton } from '@/components/ui/skeleton'
import { CommandPaletteHost } from '@/components/CommandPaletteHost'
import { NavRail } from './NavRail'
import { cn } from '@/lib/utils'

const COLLAPSED_KEY = 'infra-hub-sidebar-collapsed'

function readCollapsed(): boolean {
  try {
    return localStorage.getItem(COLLAPSED_KEY) === 'true'
  } catch {
    return false
  }
}

/** Layout route: navigation rail (drawer on mobile), command palette and the page outlet. */
export function AppShell() {
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [collapsed, setCollapsed] = useState(readCollapsed)
  const [paletteOpen, setPaletteOpen] = useState(false)

  useEffect(() => {
    try {
      localStorage.setItem(COLLAPSED_KEY, String(collapsed))
    } catch {
      // The preference simply will not persist.
    }
  }, [collapsed])

  const openPalette = useCallback(() => setPaletteOpen(true), [])

  return (
    <div className="flex h-dvh overflow-hidden bg-background">
      <aside className={cn('hidden shrink-0 md:block', collapsed ? 'w-[4.5rem]' : 'w-60')}>
        <NavRail
          collapsed={collapsed}
          onToggleCollapse={() => setCollapsed((current) => !current)}
          onOpenPalette={openPalette}
        />
      </aside>

      <Sheet open={drawerOpen} onOpenChange={setDrawerOpen}>
        <SheetContent>
          <SheetTitle className="sr-only">Navigation</SheetTitle>
          <SheetDescription className="sr-only">Pages and service status</SheetDescription>
          <NavRail onNavigate={() => setDrawerOpen(false)} onOpenPalette={openPalette} />
        </SheetContent>
      </Sheet>

      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex h-14 shrink-0 items-center gap-2 border-b bg-card px-3 md:hidden">
          <Button
            variant="ghost"
            size="icon"
            onClick={() => setDrawerOpen(true)}
            aria-label="Open navigation"
          >
            <Menu />
          </Button>
          <span className="flex-1 font-semibold">Infra Hub</span>
          <Button
            variant="ghost"
            size="icon"
            onClick={openPalette}
            aria-label="Open command palette"
          >
            <Search />
          </Button>
        </div>
        <main className="min-h-0 flex-1 overflow-auto">
          <div className="mx-auto w-full max-w-[1400px] px-4 py-6 md:px-8">
            <Suspense fallback={<Skeleton className="h-8 w-48" />}>
              <Outlet />
            </Suspense>
          </div>
        </main>
      </div>

      <CommandPaletteHost open={paletteOpen} onOpenChange={setPaletteOpen} />
    </div>
  )
}
