import type { ReactNode } from 'react'

/** A row of key stats on the Overview tab. */
export function StatGrid({ children }: { children: ReactNode }) {
  return (
    <div className="grid gap-x-6 gap-y-4 rounded-lg border bg-card p-4 sm:grid-cols-2 lg:grid-cols-4">
      {children}
    </div>
  )
}
