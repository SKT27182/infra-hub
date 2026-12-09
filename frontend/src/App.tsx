import { lazy } from 'react'
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ThemeProvider } from '@/components/theme-provider'
import { AppShell, ProtectedRoute } from '@/components/layout'
import { Toaster } from '@/components/ui/sonner'
import { AuthProvider, useAuth } from '@/context/AuthContext'
import { useDocumentTitle } from '@/hooks/useDocumentTitle'
import { routeTitle } from '@/lib/route-titles'
import { DashboardPage } from '@/pages/DashboardPage'
import { LoginPage } from '@/pages/LoginPage'

const ContainersPage = lazy(() =>
  import('@/pages/ContainersPage').then((m) => ({ default: m.ContainersPage })),
)
const SettingsPage = lazy(() =>
  import('@/pages/SettingsPage').then((m) => ({ default: m.SettingsPage })),
)
const PostgresPage = lazy(() => import('@/services/postgres'))
const RedisPage = lazy(() => import('@/services/redis'))
const MongoDBPage = lazy(() => import('@/services/mongodb'))
const QdrantPage = lazy(() => import('@/services/qdrant'))
const RustFSPage = lazy(() => import('@/services/rustfs'))
const Neo4jPage = lazy(() => import('@/services/neo4j'))
const OpenSearchPage = lazy(() => import('@/services/opensearch'))

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 1000 * 5,
      retry: 1,
    },
  },
})

function ProtectedLayout() {
  return (
    <ProtectedRoute>
      <AppShell />
    </ProtectedRoute>
  )
}

function AppRoutes() {
  const { isAuthenticated } = useAuth()
  const location = useLocation()
  useDocumentTitle(routeTitle(location.pathname))

  return (
    <Routes>
      <Route
        path="/login"
        element={isAuthenticated ? <Navigate to="/" replace /> : <LoginPage />}
      />
      <Route element={<ProtectedLayout />}>
        <Route index element={<DashboardPage />} />
        <Route path="containers" element={<ContainersPage />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="services/postgres" element={<PostgresPage />} />
        <Route path="services/redis" element={<RedisPage />} />
        <Route path="services/mongodb" element={<MongoDBPage />} />
        <Route path="services/qdrant" element={<QdrantPage />} />
        <Route path="services/rustfs" element={<RustFSPage />} />
        <Route path="services/neo4j" element={<Neo4jPage />} />
        <Route path="services/opensearch" element={<OpenSearchPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}

function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <ThemeProvider defaultTheme="dark" storageKey="infra-hub-theme">
          <BrowserRouter>
            <AppRoutes />
          </BrowserRouter>
          <Toaster />
        </ThemeProvider>
      </AuthProvider>
    </QueryClientProvider>
  )
}

export default App
