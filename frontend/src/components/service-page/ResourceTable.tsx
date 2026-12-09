import { useState } from 'react'
import type { ReactNode } from 'react'
import { Trash2 } from 'lucide-react'
import { Button } from '@/components/ui/button'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { EmptyState } from '@/components/EmptyState'

export interface ResourceColumn<T> {
  header: string
  cell: (item: T) => ReactNode
  align?: 'right'
}

interface ResourceTableProps<T> {
  title: string
  /** Singular noun: "database". */
  noun: string
  /** What the drop button says: "Drop database" or "Delete bucket". */
  dropLabel: string
  items: readonly T[]
  columns: readonly ResourceColumn<T>[]
  getName: (item: T) => string
  /** From the backend's `protected` flag; protected items get no drop action. */
  isProtected?: (item: T) => boolean
  /** Omit when the API has no drop for this resource. */
  onDrop?: (name: string) => void
  dropping?: boolean
  headerAction?: ReactNode
  emptyDescription: string
  emptyAction?: ReactNode
  truncatedNote?: string | null
}

/** A resource list with type-the-name drops; protected resources show no drop action. */
export function ResourceTable<T>({
  title,
  noun,
  dropLabel,
  items,
  columns,
  getName,
  isProtected,
  onDrop,
  dropping,
  headerAction,
  emptyDescription,
  emptyAction,
  truncatedNote,
}: ResourceTableProps<T>) {
  const [target, setTarget] = useState<string | null>(null)
  return (
    <section aria-label={title} className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-base font-semibold">{title}</h2>
        {headerAction}
      </div>
      {items.length === 0 ? (
        <EmptyState
          title={`No ${title.toLowerCase()} yet`}
          description={emptyDescription}
          action={emptyAction}
        />
      ) : (
        <div className="overflow-hidden rounded-lg border bg-card">
          <Table>
            <TableHeader>
              <TableRow>
                {columns.map((column) => (
                  <TableHead
                    key={column.header}
                    className={column.align === 'right' ? 'text-right' : undefined}
                  >
                    {column.header}
                  </TableHead>
                ))}
                {onDrop && <TableHead className="text-right">Actions</TableHead>}
              </TableRow>
            </TableHeader>
            <TableBody>
              {items.map((item) => {
                const name = getName(item)
                return (
                  <TableRow key={name}>
                    {columns.map((column) => (
                      <TableCell
                        key={column.header}
                        className={column.align === 'right' ? 'text-right' : undefined}
                      >
                        {column.cell(item)}
                      </TableCell>
                    ))}
                    {onDrop && (
                      <TableCell className="text-right">
                        {isProtected?.(item) ? (
                          <span className="text-xs text-muted-foreground">Protected</span>
                        ) : (
                          <Button
                            variant="ghost"
                            size="sm"
                            className="text-destructive hover:text-destructive"
                            disabled={dropping}
                            aria-label={`${dropLabel} ${name}`}
                            onClick={() => setTarget(name)}
                          >
                            <Trash2 /> {dropLabel.split(' ')[0]}
                          </Button>
                        )}
                      </TableCell>
                    )}
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
        </div>
      )}
      {truncatedNote && <p className="text-xs text-muted-foreground">{truncatedNote}</p>}
      {onDrop && (
        <ConfirmDialog
          open={target !== null}
          onOpenChange={(open) => {
            if (!open) setTarget(null)
          }}
          title={`${dropLabel} ${target ?? ''}?`}
          description={`This permanently removes the ${noun} and everything in it. It cannot be undone.`}
          confirmLabel={dropLabel}
          confirmText={target ?? ''}
          destructive
          onConfirm={() => {
            if (target) onDrop(target)
          }}
        />
      )}
    </section>
  )
}
