/** Error raised for every failed API call; mirrors the backend error envelope. */
export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly requestId: string | null

  constructor(status: number, code: string, message: string, requestId: string | null = null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.requestId = requestId
  }
}

interface ErrorBody {
  error?: { code?: unknown; message?: unknown; request_id?: unknown }
  detail?: unknown
}

function text(value: unknown): string | undefined {
  return typeof value === 'string' && value.trim() ? value : undefined
}

function validationMessage(detail: unknown): string | undefined {
  if (typeof detail === 'string') return text(detail)
  if (!Array.isArray(detail)) return undefined
  const parts = detail
    .map((item) => (item && typeof item === 'object' ? text((item as { msg?: unknown }).msg) : ''))
    .filter(Boolean)
  return parts.length ? parts.join(', ') : undefined
}

async function readBody(response: Response): Promise<ErrorBody> {
  try {
    const parsed: unknown = await response.json()
    return parsed && typeof parsed === 'object' ? (parsed as ErrorBody) : {}
  } catch {
    return {}
  }
}

/**
 * Build an ApiError from a failed response: the v2 envelope first, then FastAPI's native
 * `detail`, then a generic message. The request id falls back to the X-Request-ID header.
 */
export async function parseApiError(response: Response): Promise<ApiError> {
  const body = await readBody(response)
  const envelope = body.error
  const message =
    text(envelope?.message) ??
    validationMessage(body.detail) ??
    `Request failed (${response.status})`
  const code = text(envelope?.code) ?? 'unknown_error'
  const requestId = text(envelope?.request_id) ?? response.headers.get('X-Request-ID') ?? null
  return new ApiError(response.status, code, message, requestId)
}

export interface ErrorDetails {
  message: string
  requestId: string | null
  status: number | null
  code: string | null
}

/** Normalise anything thrown into something the UI can show. */
export function describeError(error: unknown): ErrorDetails {
  if (error instanceof ApiError) {
    return {
      message: error.message,
      requestId: error.requestId,
      status: error.status,
      code: error.code,
    }
  }
  return {
    message: error instanceof Error ? error.message : 'Something went wrong. Try again.',
    requestId: null,
    status: null,
    code: null,
  }
}
