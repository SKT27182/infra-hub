import { describe, expect, it } from 'vitest'
import {
  mongoConnect,
  neo4jConnect,
  opensearchConnect,
  postgresConnect,
  qdrantConnect,
  redisConnect,
  rustfsConnect,
  type ConnectDetails,
} from './connect'
import { makeStatus } from '@/test/fixtures'

const SECRET = 'S3CR3T-VALUE-FROM-ENV'
const admin_access = { url: 'http://x', instructions: [], api_key_required: false }
const status = makeStatus()

const all: Record<string, ConnectDetails> = {
  postgres: postgresConnect({
    admin_access,
    status,
    connection: {
      url: 'postgresql://127.0.0.1:54321/postgres',
      host: '127.0.0.1',
      port: 54321,
      user: 'infra_admin',
      password_env: 'POSTGRES_PASSWORD',
    },
    databases: [],
    databases_truncated: false,
    active_connections: 1,
    max_connections: 100,
    version: '18.7',
  }),
  redis: redisConnect({
    admin_access,
    status,
    connection: { url: 'redis://127.0.0.1:63791', host: '127.0.0.1', port: 63791 },
    memory: { used: null, peak: null },
    total_keys: 0,
    connected_clients: 1,
    blocked_clients: 0,
    redis_version: '8',
    uptime_seconds: 1,
  }),
  mongodb: mongoConnect({
    admin_access,
    status,
    connection: { url: 'mongodb://127.0.0.1:27018' },
    databases: [],
    databases_truncated: false,
    total_collections: 0,
    version: '8',
  }),
  qdrant: qdrantConnect({
    admin_access,
    status,
    connection: { url: 'http://127.0.0.1:6333', host: '127.0.0.1', port: 6333 },
    collections: [],
    collections_truncated: false,
    total_collections: 0,
  }),
  rustfs: rustfsConnect({
    admin_access,
    status,
    // The backend exposes the access key id here; the snippet must not repeat it.
    connection: {
      url: 'http://127.0.0.1:9000',
      access_key: SECRET,
      secret_key_env: 'RUSTFS_SECRET_KEY',
    },
    buckets: [],
    buckets_truncated: false,
  }),
  neo4j: neo4jConnect({
    admin_access,
    status,
    connection: {
      url: 'http://127.0.0.1:7474',
      http_url: 'http://127.0.0.1:7474',
      bolt_uri: 'bolt://127.0.0.1:7687',
      user: 'neo4j',
    },
    labels: [],
    relationship_types: [],
    node_count: 0,
    relationship_count: 0,
  }),
  opensearch: opensearchConnect({
    admin_access,
    status,
    connection: {
      url: 'http://127.0.0.1:9200',
      host: '127.0.0.1',
      port: 9200,
      dashboards_url: 'http://127.0.0.1:5601',
    },
    cluster: { name: null, status: null, number_of_nodes: null, active_shards: null },
    indices: [],
    total_indices: 0,
    indices_truncated: false,
  }),
}

describe('connect snippets', () => {
  it('never contain a secret value, only variable references', () => {
    for (const details of Object.values(all)) {
      const text = JSON.stringify(details)
      expect(text).not.toContain(SECRET)
    }
  })

  it('reference the secret variables that Infra Hub documents', () => {
    expect(all.postgres.envLines[0]).toBe(
      'DATABASE_URL=postgresql://infra_admin:${POSTGRES_PASSWORD}@127.0.0.1:54321/<database>',
    )
    expect(all.redis.envLines[0]).toBe('REDIS_URL=redis://:${REDIS_PASSWORD}@127.0.0.1:63791')
    expect(all.mongodb.envLines[0]).toBe(
      'MONGODB_URL=mongodb://${MONGO_USER}:${MONGO_PASSWORD}@127.0.0.1:27018',
    )
    expect(all.qdrant.envLines).toContain('QDRANT_API_KEY=${QDRANT_API_KEY}')
    expect(all.rustfs.envLines).toEqual([
      'S3_ENDPOINT=http://127.0.0.1:9000',
      'S3_ACCESS_KEY_ID=${RUSTFS_ACCESS_KEY}',
      'S3_SECRET_ACCESS_KEY=${RUSTFS_SECRET_KEY}',
    ])
    expect(all.neo4j.envLines).toContain('NEO4J_PASSWORD=${NEO4J_PASSWORD}')
    expect(all.opensearch.envLines).toEqual(['OPENSEARCH_URL=http://127.0.0.1:9200'])
  })

  it('every dollar-brace token in an env line is a variable reference', () => {
    for (const details of Object.values(all)) {
      for (const line of details.envLines) {
        for (const match of line.matchAll(/\$\{([^}]*)\}/g)) {
          expect(match[1]).toMatch(/^[A-Z][A-Z0-9_]*$/)
        }
      }
    }
  })
})
