import type { ServiceAction, ServiceStatus, AdminContainerStatus } from '@/lib/api'

/** What a status lamp can show. Colour carries meaning only; every state has a text label. */
export type LampState =
  | 'running'
  | 'starting'
  | 'stopping'
  | 'restarting'
  | 'unhealthy'
  | 'stopped'
  | 'on-demand'
  | 'error'
  | 'unavailable'

export const LAMP_LABELS: Record<LampState, string> = {
  running: 'Running',
  starting: 'Starting',
  stopping: 'Stopping',
  restarting: 'Restarting',
  unhealthy: 'Unhealthy',
  stopped: 'Stopped',
  'on-demand': 'Off',
  error: 'Error',
  unavailable: 'Docker unavailable',
}

/** States where something is in flight, so the lamp pulses. */
export const TRANSITIONAL_STATES: readonly LampState[] = ['starting', 'stopping', 'restarting']

const PENDING_STATE: Record<ServiceAction, LampState> = {
  start: 'starting',
  stop: 'stopping',
  restart: 'restarting',
}

export const DOCKER_UNAVAILABLE = 'docker_unavailable'
const MISSING = 'not_found'

interface ContainerLike {
  running: boolean
  healthy: boolean
  status: string
}

/** Map a Docker-derived container status to a lamp state (no in-flight action). */
export function containerLampState(container: ContainerLike): LampState {
  if (container.status === DOCKER_UNAVAILABLE) return 'unavailable'
  if (container.status === 'restarting') return 'restarting'
  if (container.status === 'dead') return 'error'
  if (!container.running) return 'stopped'
  return container.healthy ? 'running' : 'unhealthy'
}

/** Lamp state for a service, optionally overridden by the action currently in flight. */
export function serviceLampState(
  status: ServiceStatus,
  pending: ServiceAction | null = null,
): LampState {
  if (pending) return PENDING_STATE[pending]
  return containerLampState(status)
}

/** Label for a service state; a container that was never created reads "Not created". */
export function serviceStateLabel(status: ServiceStatus, state: LampState): string {
  if (state === 'stopped' && status.status === MISSING) return 'Not created'
  return LAMP_LABELS[state]
}

export function adminLampState(
  admin: AdminContainerStatus,
  pending: 'start' | 'stop' | null = null,
): LampState {
  if (pending) return pending === 'start' ? 'starting' : 'stopping'
  const state = containerLampState(admin)
  return state === 'stopped' ? 'on-demand' : state
}

export interface SummaryService {
  displayName: string
  state: LampState
}

function plural(count: number, one: string, many: string): string {
  return count === 1 ? one : many
}

function joinNames(names: string[]): string {
  if (names.length <= 1) return names.join('')
  return `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`
}

const PROBLEM_WORDS: Partial<Record<LampState, string>> = {
  stopped: 'stopped',
  unhealthy: 'unhealthy',
  starting: 'starting',
  stopping: 'stopping',
  restarting: 'restarting',
  error: 'failing',
}
const PROBLEM_ORDER: LampState[] = [
  'stopped',
  'unhealthy',
  'error',
  'starting',
  'stopping',
  'restarting',
]

/** One-sentence state of the whole fleet for the top of the dashboard. */
export function summarizeServices(services: SummaryService[]): string {
  if (services.length === 0) return 'No services found.'
  if (services.every((service) => service.state === 'unavailable')) {
    return 'Docker is unavailable — start Docker and this page will recover.'
  }
  const total = services.length
  const running = services.filter((service) => service.state === 'running').length
  if (running === total) {
    return `All ${total} ${plural(total, 'service is', 'services are')} running.`
  }
  const sentences = [`${running} of ${total} ${plural(total, 'service', 'services')} running.`]
  for (const state of PROBLEM_ORDER) {
    const names = services.filter((service) => service.state === state).map((s) => s.displayName)
    if (names.length === 0) continue
    sentences.push(
      `${joinNames(names)} ${plural(names.length, 'is', 'are')} ${PROBLEM_WORDS[state]}.`,
    )
  }
  return sentences.join(' ')
}

/** Actions that make sense for the service's current state. */
export function availableActions(state: LampState): ServiceAction[] {
  if (state === 'stopped') return ['start']
  if (state === 'running' || state === 'unhealthy') return ['stop', 'restart']
  return []
}
