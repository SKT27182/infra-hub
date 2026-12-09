import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import {
  getContainersHealth,
  getInfraContainers,
  runContainerAction,
  type ApiError,
  type ServiceAction,
  type ServiceActionResponse,
} from '@/lib/api'
import { notifyFailure } from '@/hooks/useServices'
import { POLL_INTERVAL_MS, queryKeys } from '@/hooks/query-keys'

export function useInfraContainers() {
  return useQuery({
    queryKey: queryKeys.containers.infra,
    queryFn: ({ signal }) => getInfraContainers(signal),
    refetchInterval: POLL_INTERVAL_MS,
  })
}

export function useContainersHealth() {
  return useQuery({
    queryKey: queryKeys.containers.health,
    queryFn: ({ signal }) => getContainersHealth(signal),
    refetchInterval: POLL_INTERVAL_MS,
  })
}

export interface ContainerActionVariables {
  id: string
  name: string
  action: ServiceAction
}

const PAST_TENSE: Record<ServiceAction, string> = {
  start: 'started',
  stop: 'stopped',
  restart: 'restarted',
}

export function useContainerAction() {
  const queryClient = useQueryClient()
  return useMutation<ServiceActionResponse, ApiError, ContainerActionVariables>({
    mutationFn: ({ id, action }) => runContainerAction(id, action),
    onSuccess: (_result, { name, action }) => {
      toast.success(`${name} ${PAST_TENSE[action]}`)
      return Promise.all([
        queryClient.invalidateQueries({ queryKey: queryKeys.containers.all }),
        queryClient.invalidateQueries({ queryKey: queryKeys.services.all }),
      ])
    },
    onError: (error, { name, action }) => {
      notifyFailure(`Could not ${action} ${name}`, error)
    },
  })
}
