import { useState } from 'react'
import type { FormEvent } from 'react'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { describeError } from '@/lib/api-error'
import type { NameCheck } from '@/lib/resource-names'

interface CreateNameDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  /** "New database". */
  title: string
  /** "Database name". */
  label: string
  /** Button text, e.g. "Create database". */
  submitLabel: string
  description: string
  /** Mirrors the backend rules; returns the first failing rule or null. */
  check: (name: string) => NameCheck
  create: (name: string) => Promise<unknown>
}

function CreateForm({
  onOpenChange,
  label,
  submitLabel,
  check,
  create,
}: Omit<CreateNameDialogProps, 'open' | 'title' | 'description'>) {
  const [name, setName] = useState('')
  const [serverError, setServerError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const rule = name ? check(name) : null
  const valid = name.length > 0 && rule === null

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (!valid || submitting) return
    setSubmitting(true)
    setServerError(null)
    try {
      await create(name)
      onOpenChange(false)
    } catch (caught) {
      setServerError(describeError(caught).message)
      setSubmitting(false)
    }
  }

  const error = rule ?? serverError
  return (
    <form onSubmit={submit} className="grid gap-4">
      <div className="space-y-1.5">
        <Label htmlFor="new-resource-name">{label}</Label>
        <Input
          id="new-resource-name"
          className="font-mono"
          autoComplete="off"
          spellCheck={false}
          autoFocus
          value={name}
          aria-invalid={error ? true : undefined}
          aria-describedby="new-resource-error"
          onChange={(event) => {
            setName(event.target.value)
            setServerError(null)
          }}
        />
        <p id="new-resource-error" role="alert" className="min-h-4 text-xs text-destructive">
          {error}
        </p>
      </div>
      <DialogFooter>
        <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
          Cancel
        </Button>
        <Button type="submit" disabled={!valid || submitting}>
          {submitting ? 'Creating…' : submitLabel}
        </Button>
      </DialogFooter>
    </form>
  )
}

/** Dialog with a controlled name input; rule failures show before sending, server errors after. */
export function CreateNameDialog({
  open,
  onOpenChange,
  title,
  description,
  ...form
}: CreateNameDialogProps) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>
        <CreateForm onOpenChange={onOpenChange} {...form} />
      </DialogContent>
    </Dialog>
  )
}
