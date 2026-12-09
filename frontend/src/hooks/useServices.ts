import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import {
  getServiceInfo,
  getServiceLogs,
  getServicesOverview,
  runAdminAction,
  runServiceAction,
  type ApiError,
  type ServiceAction,
  type ServiceActionResponse,
  type ServiceInfoFor,
  type ServiceInfoName,
  type ServiceOverview,
} from '@/lib/api'
import { adminUiLabel } from '@/lib/services-meta'
import { describeError } from '@/lib/api-error'
import { POLL_INTERVAL_MS, queryKeys } from '@/hooks/query-keys'

/** Dashboard and navigation data: status plus one cheap metric per service (cached 5 s). */
export function useServicesOverview() {
  return useQuery({
    queryKey: queryKeys.services.overview,
    queryFn: ({ signal }) => getServicesOverview(signal),
    refetchInterval: POLL_INTERVAL_MS,
  })
}

/** Detailed, service-specific info. Not polled and never used by the dashboard. */
export function useServiceInfo<N extends ServiceInfoName>(name: N, enabled = true) {
  return useQuery<ServiceInfoFor<N>, ApiError>({
    queryKey: queryKeys.services.info(name),
    queryFn: ({ signal }) => getServiceInfo(name, signal),
    enabled,
  })
}

export const LOG_REFRESH_MS = 10_000

export function useServiceLogs(name: string, tail: number, autoRefresh: boolean) {
  return useQuery({
    queryKey: queryKeys.services.logs(name, tail),
    queryFn: ({ signal }) => getServiceLogs(name, tail, signal),
    enabled: Boolean(name),
    refetchInterval: autoRefresh ? LOG_REFRESH_MS : false,
  })
}

const PAST_TENSE: Record<ServiceAction, string> = {
  start: 'started',
  stop: 'stopped',
  restart: 'restarted',
}

/** Refresh everything that shows this service (status, info, logs) and the container lists. */
export function invalidateService(queryClient: QueryClient, name: string): Promise<unknown> {
  return Promise.all([
    queryClient.invalidateQueries({ queryKey: queryKeys.services.overview }),
    queryClient.invalidateQueries({ queryKey: queryKeys.services.one(name) }),
    queryClient.invalidateQueries({ queryKey: queryKeys.containers.all }),
  ])
}

export function notifyFailure(title: string, error: unknown): void {
  const { message, requestId } = describeError(error)
  toast.error(title, {
    description: requestId ? `${message} (request ${requestId})` : message,
  })
}

export interface ServiceActionVariables {
  name: string
  displayName: string
  action: ServiceAction
}

/** Start, stop or restart a service; toasts use the same verb as the button that was pressed. */
export function useServiceAction() {
  const queryClient = useQueryClient()
  return useMutation<ServiceActionResponse, ApiError, ServiceActionVariables>({
    mutationFn: ({ name, action }) => runServiceAction(name, action),
    onSuccess: (_result, { name, displayName, action }) => {
      toast.success(`${displayName} ${PAST_TENSE[action]}`)
      return invalidateService(queryClient, name)
    },
    onError: (error, { displayName, action }) => {
      notifyFailure(`Could not ${action} ${displayName}`, error)
    },
  })
}

export interface AdminActionVariables {
  name: string
  adminLabel: string
  action: 'start' | 'stop'
}

/** Start or stop a service's on-demand admin UI container. */
export function useAdminAction() {
  const queryClient = useQueryClient()
  return useMutation<ServiceActionResponse, ApiError, AdminActionVariables>({
    mutationFn: ({ name, action }) => runAdminAction(name, action),
    onSuccess: (_result, { name, adminLabel, action }) => {
      toast.success(`${adminLabel} ${PAST_TENSE[action]}`)
      return invalidateService(queryClient, name)
    },
    onError: (error, { adminLabel, action }) => {
      notifyFailure(`Could not ${action} ${adminLabel}`, error)
    },
  })
}

/** Action state and handlers for one service's controls (rack row and service page share it). */
export function useServiceControls(service: Pick<ServiceOverview, 'name' | 'display_name'>) {
  const serviceAction = useServiceAction()
  const adminAction = useAdminAction()
  const { name, display_name: displayName } = service
  return {
    pending: serviceAction.isPending ? serviceAction.variables.action : null,
    adminPending: adminAction.isPending ? adminAction.variables.action : null,
    onAction: (action: ServiceAction) => serviceAction.mutate({ name, displayName, action }),
    onAdminAction: (action: 'start' | 'stop') =>
      adminAction.mutate({ name, adminLabel: adminUiLabel(name), action }),
  }
}
