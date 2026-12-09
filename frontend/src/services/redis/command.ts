export type Tokenized = { ok: true; tokens: string[] } | { ok: false; error: string }

const DOUBLE_ESCAPES: Record<string, string> = { n: '\n', t: '\t', r: '\r', '\\': '\\', '"': '"' }

/**
 * Split a Redis command line into words like redis-cli does: whitespace separates words,
 * single or double quotes group words with spaces. Inside double quotes a backslash
 * escapes (\n \t \r \\ \"); inside single quotes only \' and \\ do.
 */
export function tokenizeCommand(line: string): Tokenized {
  const tokens: string[] = []
  let current = ''
  let inToken = false
  let quote: '"' | "'" | null = null

  for (let i = 0; i < line.length; i += 1) {
    const ch = line[i]
    if (quote) {
      if (ch === '\\' && i + 1 < line.length) {
        const next = line[i + 1]
        if (quote === '"' && next in DOUBLE_ESCAPES) {
          current += DOUBLE_ESCAPES[next]
          i += 1
          continue
        }
        if (quote === "'" && (next === "'" || next === '\\')) {
          current += next
          i += 1
          continue
        }
        current += ch
      } else if (ch === quote) {
        quote = null
        const after = line[i + 1]
        if (after !== undefined && !/\s/.test(after)) {
          return { ok: false, error: 'Put a space after the closing quote.' }
        }
      } else {
        current += ch
      }
    } else if (/\s/.test(ch)) {
      if (inToken) {
        tokens.push(current)
        current = ''
        inToken = false
      }
    } else if (ch === '"' || ch === "'") {
      quote = ch
      inToken = true
    } else {
      current += ch
      inToken = true
    }
  }
  if (quote) {
    return {
      ok: false,
      error: `Unclosed ${quote === '"' ? 'double' : 'single'} quote. Close it and run again.`,
    }
  }
  if (inToken) tokens.push(current)
  return { ok: true, tokens }
}
