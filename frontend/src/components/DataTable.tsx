import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { useCopy } from '@/hooks/useCopy'
import { cn } from '@/lib/utils'

interface DataTableProps {
  columns: readonly string[]
  rows: ReadonlyArray<Record<string, unknown>>
  /** The server cut the result short; shown as a note under the table. */
  truncated?: boolean
  /** Longest cell text shown before it is cut with an ellipsis. */
  maxCellChars?: number
  caption?: string
  className?: string
}

const DEFAULT_MAX_CELL_CHARS = 120

function cellText(value: unknown): string {
  if (typeof value === 'string') return value
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

interface CellProps {
  value: unknown
  maxChars: number
}

function DataCell({ value, maxChars }: CellProps) {
  const { copy } = useCopy()
  if (value === null || value === undefined) {
    return (
      <span className="font-mono text-xs text-muted-foreground italic" title="Empty value">
        null
      </span>
    )
  }
  const full = cellText(value)
  const cut = full.length > maxChars
  if (typeof value === 'object') {
    return (
      <details className="max-w-md font-mono text-xs">
        <summary className="cursor-pointer truncate" title="Show the full value">
          {cut ? `${full.slice(0, maxChars)}…` : full}
        </summary>
        <pre className="mt-1 max-h-60 overflow-auto rounded-md bg-muted p-2 whitespace-pre-wrap">
          {JSON.stringify(value, null, 2)}
        </pre>
        <button
          type="button"
          className="mt-1 text-primary hover:underline"
          onClick={() => void copy(JSON.stringify(value, null, 2), 'Cell value')}
        >
          Copy value
        </button>
      </details>
    )
  }
  return (
    <button
      type="button"
      className="max-w-md truncate rounded-sm text-left font-mono text-xs hover:underline focus-visible:outline-2 focus-visible:outline-ring"
      title={
        cut
          ? `${full.slice(0, 400)}${full.length > 400 ? '…' : ''}\n(click to copy the full value)`
          : 'Click to copy'
      }
      onClick={() => void copy(full, 'Cell value')}
    >
      {cut ? `${full.slice(0, maxChars)}…` : full}
    </button>
  )
}

/** Query results: sticky header, horizontal scroll, mono cells, copy on click. */
export function DataTable({
  columns,
  rows,
  truncated = false,
  maxCellChars = DEFAULT_MAX_CELL_CHARS,
  caption,
  className,
}: DataTableProps) {
  return (
    <div className={cn('space-y-2', className)}>
      <div className="max-h-96 overflow-auto rounded-lg border">
        <Table>
          {caption && <caption className="sr-only">{caption}</caption>}
          <TableHeader>
            <TableRow>
              {columns.map((column) => (
                <TableHead key={column} className="font-mono">
                  {column}
                </TableHead>
              ))}
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((row, index) => (
              <TableRow key={index}>
                {columns.map((column) => (
                  <TableCell key={column}>
                    <DataCell value={row[column]} maxChars={maxCellChars} />
                  </TableCell>
                ))}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      {truncated && (
        <p className="text-xs text-muted-foreground">
          Showing the first {rows.length} rows. Narrow the query to see the rest.
        </p>
      )}
    </div>
  )
}
