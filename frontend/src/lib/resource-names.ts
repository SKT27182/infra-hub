/**
 * Client-side mirrors of the backend name validators (backend/app/validators.py), so the
 * dialog can name the rule that failed before the request is sent. The server stays the
 * authority: it still answers 422 for anything these let through.
 */

export type NameCheck = string | null

const DATABASE_START = /^[A-Za-z_]/
const DATABASE_CHARS = /^[A-Za-z0-9_-]+$/
const BUCKET_CHARS = /^[a-z0-9.-]+$/
const BUCKET_EDGE = /^[a-z0-9].*[a-z0-9]$/
const IPV4 = /^\d{1,3}(\.\d{1,3}){3}$/

/** First failing rule for a PostgreSQL database name, or null when it is valid. */
export function checkDatabaseName(name: string): NameCheck {
  if (name.length === 0) return 'Enter a name.'
  if (name.length > 63) return 'Use at most 63 characters.'
  if (!DATABASE_START.test(name)) return 'Start with a letter or an underscore.'
  if (!DATABASE_CHARS.test(name)) return 'Use only letters, digits, underscores and hyphens.'
  return null
}

/** First failing rule for an S3 bucket name, or null when it is valid. */
export function checkBucketName(name: string): NameCheck {
  if (name.length < 3 || name.length > 63) return 'Use 3 to 63 characters.'
  if (!BUCKET_CHARS.test(name)) {
    return 'Use only lowercase letters, digits, hyphens and dots.'
  }
  if (!BUCKET_EDGE.test(name)) return 'Start and end with a lowercase letter or a digit.'
  if (name.includes('..') || name.includes('.-') || name.includes('-.')) {
    return 'Do not put a dot next to another dot or a hyphen.'
  }
  if (IPV4.test(name)) return 'Do not format the name like an IP address.'
  return null
}
