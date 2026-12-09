import type { ServiceOverview, ServiceStatus } from '@/lib/api'

export function makeStatus(overrides: Partial<ServiceStatus> = {}): ServiceStatus {
  return {
    name: 'redis',
    display_name: 'Redis',
    running: true,
    healthy: true,
    container_id: 'abc123',
    container_name: 'infra-redis',
    status: 'running',
    ports: ['63791:6379/tcp'],
    admin_url: null,
    admin: null,
    ...overrides,
  }
}

export function makeOverview(
  overrides: Partial<ServiceStatus> = {},
  metric: ServiceOverview['metric'] = { label: 'keys', value: 3401 },
): ServiceOverview {
  const status = makeStatus(overrides)
  return {
    name: status.name,
    display_name: status.display_name,
    status,
    metric,
    version: '8.8.6',
    connection_url: 'redis://127.0.0.1:63791',
  }
}

export const STOPPED: Partial<ServiceStatus> = {
  running: false,
  healthy: false,
  status: 'exited',
  ports: [],
}
