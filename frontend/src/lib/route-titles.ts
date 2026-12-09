const SERVICE_TITLES: Record<string, string> = {
  postgres: 'PostgreSQL',
  redis: 'Redis',
  mongodb: 'MongoDB',
  qdrant: 'Qdrant',
  rustfs: 'RustFS',
  neo4j: 'Neo4j',
  opensearch: 'OpenSearch',
}

const PAGE_TITLES: Record<string, string> = {
  '/': 'Services',
  '/containers': 'Containers',
  '/settings': 'Settings',
  '/login': 'Sign in',
}

/** Document title for a pathname: "Redis - Infra Hub". */
export function routeTitle(pathname: string): string {
  const service = pathname.match(/^\/services\/([^/]+)\/?$/)?.[1]
  const page = PAGE_TITLES[pathname] ?? (service ? SERVICE_TITLES[service] : undefined)
  return page ? `${page} — Infra Hub` : 'Infra Hub'
}
