/** Static presentation facts about the managed services (the API does not carry these). */

/** Detachable admin UI containers, started on demand. */
export const ADMIN_UI_LABELS: Record<string, string> = {
  postgres: 'pgAdmin',
  redis: 'RedisInsight',
  mongodb: 'Mongo Express',
  opensearch: 'OpenSearch Dashboards',
}

/** Consoles that ship inside the service itself. */
export const BUILT_IN_CONSOLE_LABELS: Record<string, string> = {
  rustfs: 'RustFS console',
  qdrant: 'Qdrant dashboard',
  neo4j: 'Neo4j Browser',
}

export function adminUiLabel(serviceName: string): string {
  return ADMIN_UI_LABELS[serviceName] ?? BUILT_IN_CONSOLE_LABELS[serviceName] ?? 'admin UI'
}

export function servicePath(name: string): string {
  return `/services/${encodeURIComponent(name)}`
}

const NUMBER = new Intl.NumberFormat('en-US')

export function formatNumber(value: number): string {
  return NUMBER.format(value)
}

/** "12" and "databases" (singular for 1), or null when the service could not report a value. */
export function metricParts(metric: {
  label: string
  value: number | null
}): { value: string; unit: string } | null {
  if (metric.value === null) return null
  return {
    value: formatNumber(metric.value),
    unit: metric.value === 1 ? singular(metric.label) : metric.label,
  }
}

const IRREGULAR_SINGULARS: Record<string, string> = { indices: 'index', indexes: 'index' }

function singular(label: string): string {
  if (IRREGULAR_SINGULARS[label]) return IRREGULAR_SINGULARS[label]
  return label.endsWith('s') ? label.slice(0, -1) : label
}

export function formatBytes(bytes: number): string {
  if (bytes <= 0) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  const exponent = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1)
  const value = bytes / 1024 ** exponent
  return `${Number(value.toFixed(1))} ${units[exponent]}`
}

/** "2026-12-09 14:03" in the browser's locale and zone, or an em dash when unknown. */
export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return date.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}
