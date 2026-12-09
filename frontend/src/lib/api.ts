import type { components, paths } from '@/lib/api-schema'
import { ApiError } from '@/lib/api-error'
import { LOGIN_PATH, createAuthFetch, createTokenStore, loginRedirectTarget } from '@/lib/auth-http'

export { ApiError } from '@/lib/api-error'

export const API_BASE = '/api/v2'

export const tokenStore = createTokenStore(
  typeof sessionStorage === 'undefined' ? undefined : sessionStorage,
)

function redirectToLogin() {
  if (window.location.pathname !== LOGIN_PATH) {
    const current = window.location.pathname + window.location.search
    window.location.assign(loginRedirectTarget(current))
  }
}

const fetchWithAuth = createAuthFetch({
  fetchFn: (input, init) => fetch(input, init),
  store: tokenStore,
  onUnauthorized: redirectToLogin,
})

// --- Types derived from the generated OpenAPI schema ---------------------------------------

type Schemas = components['schemas']
type Method = 'get' | 'post' | 'patch' | 'delete'

type JsonContent<R> = R extends { content: { 'application/json': infer J } } ? J : never
type OkJson<P extends keyof paths, M extends Method> =
  paths[P] extends Record<M, infer Op>
    ? Op extends { responses: infer R }
      ? R extends { 200: infer Ok }
        ? JsonContent<Ok>
        : R extends { 201: infer Created }
          ? JsonContent<Created>
          : never
      : never
    : never
type JsonBody<P extends keyof paths, M extends Method> =
  paths[P] extends Record<M, infer Op>
    ? Op extends { requestBody: { content: { 'application/json': infer B } } }
      ? B
      : never
    : never

export type ServiceStatus = Schemas['ServiceStatus']
export type AdminContainerStatus = Schemas['AdminContainerStatus']
export type AdminAccess = Schemas['AdminAccess']
export type ServiceOverview = Schemas['ServiceOverview']
export type OverviewMetric = Schemas['OverviewMetric']
export type ServicesOverviewResponse = Schemas['ServicesOverviewResponse']
export type ServiceLogsResponse = Schemas['ServiceLogsResponse']
export type ServiceActionResponse = Schemas['ServiceActionResponse']
export type ServiceAction = ServiceActionResponse['action']
export type ContainerSummary = Schemas['ContainerSummary']
export type ContainersHealthResponse = Schemas['ContainersHealthResponse']
export type ContainerHealthItem = Schemas['ContainerHealthItem']
export type InfraUser = Schemas['PublicUser']
export type TokenResponse = Schemas['TokenResponse']
export type ResourceCreated = Schemas['ResourceCreated']

export type ServiceInfoResponse = OkJson<'/api/v2/services/{name}/info', 'get'>
export type ServiceInfoName = ServiceInfoResponse['name']
export type ServiceInfoFor<N extends ServiceInfoName> = Extract<ServiceInfoResponse, { name: N }>

export type PostgresQueryRequest = Schemas['PostgresQueryRequest']
export type PostgresQueryResponse = Schemas['PostgresQueryResponse']
export type RedisQueryRequest = Schemas['RedisQueryRequest']
export type RedisQueryResponse = Schemas['RedisQueryResponse']
export type MongoQueryRequest = JsonBody<'/api/v2/services/mongodb/query', 'post'>
export type MongoQueryResponse = OkJson<'/api/v2/services/mongodb/query', 'post'>
export type QdrantQueryRequest = JsonBody<'/api/v2/services/qdrant/query', 'post'>
export type QdrantQueryResponse = OkJson<'/api/v2/services/qdrant/query', 'post'>
export type RustFSQueryRequest = JsonBody<'/api/v2/services/rustfs/query', 'post'>
export type RustFSQueryResponse = OkJson<'/api/v2/services/rustfs/query', 'post'>
export type Neo4jQueryRequest = JsonBody<'/api/v2/services/neo4j/query', 'post'>
export type Neo4jQueryResponse = OkJson<'/api/v2/services/neo4j/query', 'post'>
export type OpenSearchQueryRequest = JsonBody<'/api/v2/services/opensearch/query', 'post'>
export type OpenSearchQueryResponse = OkJson<'/api/v2/services/opensearch/query', 'post'>

// --- Request helper -------------------------------------------------------------------------

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'DELETE'
  body?: unknown
  query?: Record<string, string | number | boolean | undefined>
  signal?: AbortSignal
}

function withQuery(path: string, query: RequestOptions['query']): string {
  if (!query) return path
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined) params.set(key, String(value))
  }
  const suffix = params.toString()
  return suffix ? `${path}?${suffix}` : path
}

/**
 * The single place that talks to the API: adds auth, serialises JSON, turns every failure
 * (including network errors) into an ApiError and returns `undefined` for 204 responses.
 * Callers declare the response type from the generated schema; the server validates
 * requests, so the response shape is the contract.
 */
async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' }
  const init: RequestInit = { method: options.method ?? 'GET', headers, signal: options.signal }
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json'
    init.body = JSON.stringify(options.body)
  }
  let response: Response
  try {
    response = await fetchWithAuth(withQuery(`${API_BASE}${path}`, options.query), init)
  } catch (error) {
    if (error instanceof ApiError) throw error
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiError(
      0,
      'network_error',
      'Could not reach Infra Hub. Check your connection and try again.',
    )
  }
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

const enc = encodeURIComponent

// --- Services -------------------------------------------------------------------------------

export const getServicesOverview = (signal?: AbortSignal) =>
  request<ServicesOverviewResponse>('/services/overview', { signal })

export function getServiceInfo<N extends ServiceInfoName>(
  name: N,
  signal?: AbortSignal,
): Promise<ServiceInfoFor<N>> {
  return request<ServiceInfoFor<N>>(`/services/${enc(name)}/info`, { signal })
}

export const getServiceLogs = (name: string, tail = 100, signal?: AbortSignal) =>
  request<ServiceLogsResponse>(`/services/${enc(name)}/logs`, { query: { tail }, signal })

export const runServiceAction = (name: string, action: ServiceAction) =>
  request<ServiceActionResponse>(`/services/${enc(name)}/${action}`, { method: 'POST' })

/** Admin UI containers only start and stop; there is no restart endpoint. */
export const runAdminAction = (name: string, action: 'start' | 'stop') =>
  request<ServiceActionResponse>(`/services/${enc(name)}/admin/${action}`, { method: 'POST' })

// --- Containers -----------------------------------------------------------------------------

export const getInfraContainers = (signal?: AbortSignal) =>
  request<ContainerSummary[]>('/containers/infra', { signal })

export const getContainersHealth = (signal?: AbortSignal) =>
  request<ContainersHealthResponse>('/containers/health', { signal })

export const runContainerAction = (id: string, action: ServiceAction) =>
  request<ServiceActionResponse>(`/containers/${enc(id)}/${action}`, { method: 'POST' })

// --- Service queries and resources ----------------------------------------------------------

export const postgresQuery = (body: PostgresQueryRequest) =>
  request<PostgresQueryResponse>('/services/postgres/query', { method: 'POST', body })

export const redisQuery = (body: RedisQueryRequest) =>
  request<RedisQueryResponse>('/services/redis/query', { method: 'POST', body })

export const mongodbQuery = (body: MongoQueryRequest) =>
  request<MongoQueryResponse>('/services/mongodb/query', { method: 'POST', body })

export const qdrantQuery = (body: QdrantQueryRequest) =>
  request<QdrantQueryResponse>('/services/qdrant/query', { method: 'POST', body })

export const rustfsQuery = (body: RustFSQueryRequest) =>
  request<RustFSQueryResponse>('/services/rustfs/query', { method: 'POST', body })

export const neo4jQuery = (body: Neo4jQueryRequest) =>
  request<Neo4jQueryResponse>('/services/neo4j/query', { method: 'POST', body })

export const opensearchQuery = (body: OpenSearchQueryRequest) =>
  request<OpenSearchQueryResponse>('/services/opensearch/query', { method: 'POST', body })

export const createPostgresDatabase = (name: string) =>
  request<ResourceCreated>(`/services/postgres/databases/${enc(name)}`, { method: 'POST' })

export const dropPostgresDatabase = (name: string) =>
  request<void>(`/services/postgres/databases/${enc(name)}`, { method: 'DELETE' })

export const createRustFSBucket = (name: string) =>
  request<ResourceCreated>(`/services/rustfs/buckets/${enc(name)}`, { method: 'POST' })

export const dropRustFSBucket = (name: string) =>
  request<void>(`/services/rustfs/buckets/${enc(name)}`, { method: 'DELETE' })

export const dropMongoDatabase = (name: string) =>
  request<void>(`/services/mongodb/databases/${enc(name)}`, { method: 'DELETE' })

export const dropQdrantCollection = (name: string) =>
  request<void>(`/services/qdrant/collections/${enc(name)}`, { method: 'DELETE' })

export const dropOpenSearchIndex = (name: string) =>
  request<void>(`/services/opensearch/indices/${enc(name)}`, { method: 'DELETE' })

// --- Auth -----------------------------------------------------------------------------------

export const getMe = () => request<InfraUser>('/auth/me')

function storeToken(body: TokenResponse): InfraUser {
  tokenStore.set(body.access_token)
  return body.user
}

export async function loginUser(email: string, password: string): Promise<InfraUser> {
  const body = await request<TokenResponse>('/auth/login', {
    method: 'POST',
    body: { email, password },
  })
  return storeToken(body)
}

/** Revokes every token of this account (all devices); the local token is always cleared. */
export async function logoutUser(): Promise<void> {
  try {
    await request<void>('/auth/logout', { method: 'POST' })
  } finally {
    tokenStore.clear()
  }
}

export const updateProfile = (name: string) =>
  request<InfraUser>('/auth/me/profile', { method: 'PATCH', body: { name } })

/** Other sessions are revoked server-side; the fresh token keeps this tab signed in. */
export async function changePassword(
  currentPassword: string,
  newPassword: string,
): Promise<InfraUser> {
  const body = await request<TokenResponse>('/auth/me/password', {
    method: 'POST',
    body: { current_password: currentPassword, new_password: newPassword },
  })
  return storeToken(body)
}
