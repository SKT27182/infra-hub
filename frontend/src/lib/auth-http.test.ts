import { describe, expect, it, vi } from 'vitest'

import {
  TOKEN_STORAGE_KEY,
  createAuthFetch,
  createTokenStore,
  loginRedirectTarget,
  safeNextPath,
  type TokenStorage,
} from './auth-http'

function memoryStorage(initial: Record<string, string> = {}): TokenStorage & {
  data: Map<string, string>
} {
  const data = new Map(Object.entries(initial))
  return {
    data,
    getItem: (key) => data.get(key) ?? null,
    setItem: (key, value) => void data.set(key, value),
    removeItem: (key) => void data.delete(key),
  }
}

function jsonResponse(status: number, body: unknown = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

describe('createTokenStore', () => {
  it('stores the token only under the documented key', () => {
    const storage = memoryStorage()
    const store = createTokenStore(storage)
    store.set('abc')
    expect([...storage.data.keys()]).toEqual(['infra-hub.access-token'])
    expect(store.get()).toBe('abc')
    store.clear()
    expect(store.get()).toBeNull()
  })

  it('survives storage that throws or is missing', () => {
    const broken: TokenStorage = {
      getItem: () => {
        throw new Error('blocked')
      },
      setItem: () => {
        throw new Error('blocked')
      },
      removeItem: () => {
        throw new Error('blocked')
      },
    }
    for (const store of [createTokenStore(broken), createTokenStore(undefined)]) {
      expect(store.get()).toBeNull()
      expect(() => store.set('x')).not.toThrow()
      expect(() => store.clear()).not.toThrow()
    }
  })
})

describe('safeNextPath / loginRedirectTarget', () => {
  it('keeps same-origin relative paths', () => {
    expect(safeNextPath('/services/redis?tab=1')).toBe('/services/redis?tab=1')
  })

  it.each(['//evil.example', '/\\evil.example', 'https://evil.example', 'javascript:alert(1)', ''])(
    'rejects %j',
    (raw) => {
      expect(safeNextPath(raw)).toBe('/')
    },
  )

  it('builds a login target that preserves the intended path', () => {
    expect(loginRedirectTarget('/services/redis?x=1')).toBe(
      '/login?next=%2Fservices%2Fredis%3Fx%3D1',
    )
    expect(loginRedirectTarget('/login')).toBe('/login')
    expect(loginRedirectTarget('//evil.example')).toBe('/login')
  })
})

describe('createAuthFetch', () => {
  function setup(response: Response, token: string | null = 'tok') {
    const storage = memoryStorage(token ? { [TOKEN_STORAGE_KEY]: token } : {})
    const store = createTokenStore(storage)
    const fetchFn = vi.fn(async () => response)
    const onUnauthorized = vi.fn()
    const authFetch = createAuthFetch({
      fetchFn: fetchFn as unknown as typeof fetch,
      store,
      onUnauthorized,
    })
    return { authFetch, fetchFn, onUnauthorized, store }
  }

  it('sends the bearer token and no cookies', async () => {
    const { authFetch, fetchFn } = setup(jsonResponse(200, { ok: true }))
    await authFetch('/api/v2/services', { headers: { Accept: 'application/json' } })
    const [, init] = fetchFn.mock.calls[0] as unknown as [string, RequestInit]
    const headers = new Headers(init.headers)
    expect(headers.get('Authorization')).toBe('Bearer tok')
    expect(headers.get('Accept')).toBe('application/json')
    expect(init.credentials).toBeUndefined()
  })

  it('omits Authorization without a token', async () => {
    const { authFetch, fetchFn } = setup(jsonResponse(200), null)
    await authFetch('/api/v2/auth/login', { method: 'POST' })
    const [, init] = fetchFn.mock.calls[0] as unknown as [string, RequestInit]
    expect(new Headers(init.headers).has('Authorization')).toBe(false)
  })

  it('clears the token and signals on 401', async () => {
    const { authFetch, onUnauthorized, store } = setup(
      jsonResponse(401, { error: { message: 'Authentication required' } }),
    )
    await expect(authFetch('/api/v2/services')).rejects.toThrow('Authentication required')
    expect(store.get()).toBeNull()
    expect(onUnauthorized).toHaveBeenCalledTimes(1)
  })

  it('does not treat a failed login as an expired session', async () => {
    const { authFetch, onUnauthorized, store } = setup(
      jsonResponse(401, { error: { message: 'Incorrect email or password' } }),
    )
    await expect(authFetch('/api/v2/auth/login', { method: 'POST' })).rejects.toThrow(
      'Incorrect email or password',
    )
    expect(onUnauthorized).not.toHaveBeenCalled()
    expect(store.get()).toBe('tok')
  })

  it('surfaces the 429 message from the error envelope', async () => {
    const { authFetch } = setup(
      jsonResponse(429, { error: { code: 'rate_limited', message: 'Too many login attempts' } }),
      null,
    )
    await expect(authFetch('/api/v2/auth/login', { method: 'POST' })).rejects.toThrow(
      'Too many login attempts',
    )
  })

  it('falls back to a generic message for non-JSON failures', async () => {
    const { authFetch } = setup(new Response('boom', { status: 500 }))
    await expect(authFetch('/api/v2/services')).rejects.toThrow('Request failed (500)')
  })
})
