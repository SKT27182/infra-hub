export type JsonParse<T> = { ok: true; value: T } | { ok: false; error: string }

/** Parse a JSON object typed by the user; blank means "not provided". */
export function parseJsonObject(
  text: string,
  label: string,
): JsonParse<Record<string, unknown> | null> {
  if (!text.trim()) return { ok: true, value: null }
  let parsed: unknown
  try {
    parsed = JSON.parse(text)
  } catch {
    return { ok: false, error: `${label} is not valid JSON.` }
  }
  if (parsed === null || typeof parsed !== 'object' || Array.isArray(parsed)) {
    return { ok: false, error: `${label} must be a JSON object, like {"field": "value"}.` }
  }
  return { ok: true, value: parsed as Record<string, unknown> }
}

/** Parse a JSON array of numbers (a vector). */
export function parseVector(text: string): JsonParse<number[]> {
  let parsed: unknown
  try {
    parsed = JSON.parse(text)
  } catch {
    return { ok: false, error: 'The vector is not valid JSON. Use an array like [0.1, 0.2].' }
  }
  if (
    !Array.isArray(parsed) ||
    parsed.length === 0 ||
    !parsed.every((n) => typeof n === 'number' && Number.isFinite(n))
  ) {
    return { ok: false, error: 'The vector must be a non-empty JSON array of numbers.' }
  }
  return { ok: true, value: parsed as number[] }
}
