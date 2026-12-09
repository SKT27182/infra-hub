/** One key factory so reads and invalidations always agree. */
export const queryKeys = {
  services: {
    all: ['services'] as const,
    overview: ['services', 'overview'] as const,
    one: (name: string) => ['services', name] as const,
    info: (name: string) => ['services', name, 'info'] as const,
    logs: (name: string, tail: number) => ['services', name, 'logs', tail] as const,
  },
  containers: {
    all: ['containers'] as const,
    list: (all: boolean) => ['containers', 'list', all] as const,
    infra: ['containers', 'infra'] as const,
    health: ['containers', 'health'] as const,
  },
}

export const POLL_INTERVAL_MS = 5000
