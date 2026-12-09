import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, parseApiError } from './api-error'
import { getServicesOverview, logoutUser } from './api'

function json(status: number, body: unknown, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', ...headers },
  })
}

afterEach(() => vi.unstubAllGlobals())

describe('parseApiError', () => {
  it('reads the v2 error envelope', async () => {
    const error = await parseApiError(
      json(409, {
        error: { code: 'confirmation_required', message: 'Confirm it', request_id: 'r-1' },
      }),
    )
    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({
      status: 409,
      code: 'confirmation_required',
      message: 'Confirm it',
      requestId: 'r-1',
    })
  })

  it('falls back to FastAPI validation detail and the request id header', async () => {
    const error = await parseApiError(
      json(422, { detail: [{ msg: 'field required' }] }, { 'X-Request-ID': 'hdr-9' }),
    )
    expect(error.message).toBe('field required')
    expect(error.requestId).toBe('hdr-9')
    expect(error.code).toBe('unknown_error')
  })

  it('handles non-JSON bodies with a generic message', async () => {
    const error = await parseApiError(new Response('<html>bad gateway</html>', { status: 502 }))
    expect(error).toMatchObject({ status: 502, message: 'Request failed (502)', requestId: null })
  })
})

describe('request helper', () => {
  it('resolves with undefined for 204 responses', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response(null, { status: 204 })),
    )
    await expect(logoutUser()).resolves.toBeUndefined()
  })

  it('throws ApiError with the envelope on failure', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        json(503, {
          error: {
            code: 'service_unavailable',
            message: 'Docker is unavailable',
            request_id: 'r-2',
          },
        }),
      ),
    )
    await expect(getServicesOverview()).rejects.toMatchObject({
      status: 503,
      code: 'service_unavailable',
      requestId: 'r-2',
    })
  })

  it('turns a network failure into an ApiError', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => Promise.reject(new TypeError('Failed to fetch'))),
    )
    await expect(getServicesOverview()).rejects.toMatchObject({ status: 0, code: 'network_error' })
  })
})
