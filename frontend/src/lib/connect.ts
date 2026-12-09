import type { ServiceInfoFor } from '@/lib/api'

export interface ConnectDetails {
  /** Facts about the endpoint: label and value. Secrets are never listed, only their variable. */
  facts: { label: string; value: string }[]
  /** Lines for the consuming project's .env. Secrets are `${VAR}` references, never values. */
  envLines: string[]
  /** Where the secret lives, in words. */
  secretNote: string
}

const ROOT_ENV = "Infra Hub's root .env"

function hostPort(url: string): { host: string; port: string } {
  try {
    const parsed = new URL(url)
    return { host: parsed.hostname, port: parsed.port }
  } catch {
    return { host: url, port: '' }
  }
}

function insertAuth(url: string, auth: string): string {
  return url.replace('://', `://${auth}@`)
}

export function postgresConnect(info: ServiceInfoFor<'postgres'>['info']): ConnectDetails {
  const { connection } = info
  const base = `postgresql://${connection.user}:\${${connection.password_env}}@${connection.host}:${connection.port}`
  return {
    facts: [
      { label: 'URL', value: connection.url },
      { label: 'Host', value: connection.host },
      { label: 'Port', value: String(connection.port) },
      { label: 'User', value: connection.user },
      { label: 'Password variable', value: connection.password_env },
    ],
    envLines: [`DATABASE_URL=${base}/<database>`],
    secretNote: `The password is ${connection.password_env} in ${ROOT_ENV}.`,
  }
}

export function redisConnect(info: ServiceInfoFor<'redis'>['info']): ConnectDetails {
  const { connection } = info
  return {
    facts: [
      { label: 'URL', value: connection.url },
      { label: 'Host', value: connection.host },
      { label: 'Port', value: String(connection.port) },
      { label: 'Password variable', value: 'REDIS_PASSWORD' },
    ],
    envLines: [`REDIS_URL=${insertAuth(connection.url, ':${REDIS_PASSWORD}')}`],
    secretNote: `The password is REDIS_PASSWORD in ${ROOT_ENV}.`,
  }
}

export function mongoConnect(info: ServiceInfoFor<'mongodb'>['info']): ConnectDetails {
  const { host, port } = hostPort(info.connection.url)
  return {
    facts: [
      { label: 'URL', value: info.connection.url },
      { label: 'Host', value: host },
      { label: 'Port', value: port },
      { label: 'User variable', value: 'MONGO_USER' },
      { label: 'Password variable', value: 'MONGO_PASSWORD' },
    ],
    envLines: [`MONGODB_URL=${insertAuth(info.connection.url, '${MONGO_USER}:${MONGO_PASSWORD}')}`],
    secretNote: `The credentials are MONGO_USER and MONGO_PASSWORD in ${ROOT_ENV}.`,
  }
}

export function qdrantConnect(info: ServiceInfoFor<'qdrant'>['info']): ConnectDetails {
  const { connection } = info
  return {
    facts: [
      { label: 'URL', value: connection.url },
      { label: 'Host', value: connection.host },
      { label: 'Port', value: String(connection.port) },
      { label: 'API key variable', value: 'QDRANT_API_KEY' },
    ],
    envLines: [`QDRANT_URL=${connection.url}`, 'QDRANT_API_KEY=${QDRANT_API_KEY}'],
    secretNote: `Send the key in the api-key header. It is QDRANT_API_KEY in ${ROOT_ENV}.`,
  }
}

export function rustfsConnect(info: ServiceInfoFor<'rustfs'>['info']): ConnectDetails {
  const { connection } = info
  const { host, port } = hostPort(connection.url)
  return {
    facts: [
      { label: 'S3 endpoint', value: connection.url },
      { label: 'Host', value: host },
      { label: 'Port', value: port },
      { label: 'Access key variable', value: 'RUSTFS_ACCESS_KEY' },
      { label: 'Secret key variable', value: connection.secret_key_env },
    ],
    envLines: [
      `S3_ENDPOINT=${connection.url}`,
      'S3_ACCESS_KEY_ID=${RUSTFS_ACCESS_KEY}',
      `S3_SECRET_ACCESS_KEY=\${${connection.secret_key_env}}`,
    ],
    secretNote: `Both keys live in ${ROOT_ENV}. Use path-style addressing.`,
  }
}

export function neo4jConnect(info: ServiceInfoFor<'neo4j'>['info']): ConnectDetails {
  const { connection } = info
  const { host, port } = hostPort(connection.bolt_uri)
  return {
    facts: [
      { label: 'Bolt URI', value: connection.bolt_uri },
      { label: 'Browser', value: connection.http_url },
      { label: 'Host', value: host },
      { label: 'Port', value: port },
      { label: 'User', value: connection.user },
      { label: 'Password variable', value: 'NEO4J_PASSWORD' },
    ],
    envLines: [
      `NEO4J_URI=${connection.bolt_uri}`,
      `NEO4J_USER=${connection.user}`,
      'NEO4J_PASSWORD=${NEO4J_PASSWORD}',
    ],
    secretNote: `The password is NEO4J_PASSWORD in ${ROOT_ENV}.`,
  }
}

export function opensearchConnect(info: ServiceInfoFor<'opensearch'>['info']): ConnectDetails {
  const { connection } = info
  return {
    facts: [
      { label: 'URL', value: connection.url },
      { label: 'Host', value: connection.host },
      { label: 'Port', value: String(connection.port) },
      { label: 'Dashboards', value: connection.dashboards_url },
    ],
    envLines: [`OPENSEARCH_URL=${connection.url}`],
    secretNote: 'The local stack runs without authentication.',
  }
}
