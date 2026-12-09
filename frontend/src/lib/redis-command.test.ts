import { describe, expect, it } from 'vitest'
import { tokenizeCommand } from './redis-command'

const tokens = (line: string) => {
  const result = tokenizeCommand(line)
  if (!result.ok) throw new Error(result.error)
  return result.tokens
}

describe('tokenizeCommand', () => {
  it('splits on whitespace', () => {
    expect(tokens('  GET   my-key ')).toEqual(['GET', 'my-key'])
    expect(tokens('')).toEqual([])
  })

  it('keeps quoted words together', () => {
    expect(tokens(`SET "my key" 'a b'`)).toEqual(['SET', 'my key', 'a b'])
  })

  it('keeps an empty quoted argument', () => {
    expect(tokens('SET k ""')).toEqual(['SET', 'k', ''])
  })

  it('handles escapes inside double quotes', () => {
    expect(tokens('SET k "line1\\nline2 \\"q\\" \\\\"')).toEqual([
      'SET',
      'k',
      'line1\nline2 "q" \\',
    ])
  })

  it('only unescapes quotes and backslashes in single quotes', () => {
    expect(tokens("SET k 'it\\'s \\n'")).toEqual(['SET', 'k', "it's \\n"])
  })

  it('treats the other quote as plain text inside a quote', () => {
    expect(tokens(`SET k "it's"`)).toEqual(['SET', 'k', "it's"])
  })

  it('rejects an unclosed quote', () => {
    expect(tokenizeCommand('SET k "oops')).toEqual({
      ok: false,
      error: expect.stringContaining('Unclosed double quote'),
    })
    expect(tokenizeCommand("SET k 'oops")).toMatchObject({ ok: false })
  })

  it('rejects text glued to a closing quote', () => {
    expect(tokenizeCommand('SET "a"b c')).toMatchObject({ ok: false })
  })
})
