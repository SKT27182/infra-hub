const BINARY_NOTE = 'binary'

interface BinaryValue {
  base64: string
  truncated?: boolean
}

function isBinary(value: unknown): value is BinaryValue {
  return (
    typeof value === 'object' &&
    value !== null &&
    !Array.isArray(value) &&
    typeof (value as BinaryValue).base64 === 'string' &&
    Object.keys(value).every((key) => key === 'base64' || key === 'truncated')
  )
}

export interface LabelledResult {
  value: unknown
  binaryCount: number
}

/** Replace the server's `{base64}` values with a readable "binary" label and count them. */
export function labelBinary(result: unknown): LabelledResult {
  let binaryCount = 0
  const walk = (node: unknown): unknown => {
    if (isBinary(node)) {
      binaryCount += 1
      return `${BINARY_NOTE} (base64${node.truncated ? ', cut' : ''}): ${node.base64}`
    }
    if (Array.isArray(node)) return node.map(walk)
    if (node && typeof node === 'object') {
      return Object.fromEntries(Object.entries(node).map(([key, item]) => [key, walk(item)]))
    }
    return node
  }
  return { value: walk(result), binaryCount }
}
