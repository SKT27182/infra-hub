import type { ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { useAuth } from '@/context/AuthContext'
import { loginRedirectTarget } from '@/lib/auth-http'
import { Skeleton } from '@/components/ui/skeleton'

export function ProtectedRoute({ children }: { children: ReactNode }) {
  const { isAuthenticated, isLoading } = useAuth()
  const location = useLocation()

  if (isLoading) {
    return (
      <div className="p-8" role="status" aria-label="Loading">
        <Skeleton className="h-8 w-48" />
      </div>
    )
  }
  if (!isAuthenticated) {
    return <Navigate to={loginRedirectTarget(location.pathname + location.search)} replace />
  }
  return <>{children}</>
}
