import { parseApiError } from '@/lib/api-error'

export const TOKEN_STORAGE_KEY = 'infra-hub.access-token'
export const LOGIN_PATH = '/login'

export interface TokenStorage {
  getItem(key: string): string | null
  setItem(key: string, value: string): void
  removeItem(key: string): void
}

export interface TokenStore {
  get(): string | null
  set(token: string): void
  clear(): void
}

/**
 * The access token lives in sessionStorage: it survives a reload but is dropped when the tab
 * closes, and it is never written to localStorage or put in a URL. Storage access is wrapped
 * because browsers can throw (privacy modes, disabled storage).
 */
export function createTokenStore(storage: TokenStorage | undefined): TokenStore {
  return {
    get() {
      try {
        return storage?.getItem(TOKEN_STORAGE_KEY) ?? null
      } catch {
        return null
      }
    },
    set(token) {
      try {
        storage?.setItem(TOKEN_STORAGE_KEY, token)
      } catch {
        // Storage unavailable: the session simply will not survive a reload.
      }
    },
    clear() {
      try {
        storage?.removeItem(TOKEN_STORAGE_KEY)
      } catch {
        // Nothing to clear.
      }
    },
  }
}

/** Accept only same-origin relative paths (blocks `//host`, `/\host` and absolute URLs). */
export function safeNextPath(raw: string | null | undefined, fallback = '/'): string {
  if (!raw || !raw.startsWith('/') || raw.startsWith('//') || raw.startsWith('/\\')) {
    return fallback
  }
  if ([...raw].some((ch) => ch.charCodeAt(0) < 32)) return fallback
  return raw
}

export function loginRedirectTarget(currentPath: string): string {
  const next = safeNextPath(currentPath, '')
  return next && !next.startsWith(LOGIN_PATH)
    ? `${LOGIN_PATH}?next=${encodeURIComponent(next)}`
    : LOGIN_PATH
}

export interface AuthFetchDeps {
  fetchFn: typeof fetch
  store: TokenStore
  /** Called after a 401 (outside login) once the token is cleared. */
  onUnauthorized: () => void
}

/**
 * fetch wrapper: adds `Authorization: Bearer`, clears the token and signals on 401 (except
 * for the login call, where 401 means bad credentials), and throws an ApiError built from the error envelope.
 */
export function createAuthFetch({ fetchFn, store, onUnauthorized }: AuthFetchDeps) {
  return async function authFetch(url: string, options: RequestInit = {}): Promise<Response> {
    const headers = new Headers(options.headers)
    const token = store.get()
    if (token) headers.set('Authorization', `Bearer ${token}`)
    const response = await fetchFn(url, { ...options, headers })

    if (response.status === 401 && !url.endsWith('/auth/login')) {
      store.clear()
      onUnauthorized()
    }
    if (!response.ok) {
      throw await parseApiError(response)
    }
    return response
  }
}
