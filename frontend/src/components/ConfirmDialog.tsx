import { useState } from 'react'
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

export interface ConfirmDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  title: string
  description: React.ReactNode
  /** The action's own verb, e.g. "Drop database" or "Stop Redis". */
  confirmLabel: string
  /** When set, the confirm button stays disabled until this exact text is typed. */
  confirmText?: string
  destructive?: boolean
  onConfirm: () => void
}

type BodyProps = Omit<ConfirmDialogProps, 'open'>

/** Mounted only while open, so the typed text resets every time the dialog opens. */
function ConfirmBody({
  onOpenChange,
  title,
  description,
  confirmLabel,
  confirmText,
  destructive = false,
  onConfirm,
}: BodyProps) {
  const [typed, setTyped] = useState('')
  const matches = confirmText === undefined || typed === confirmText

  const submit = () => {
    if (!matches) return
    onConfirm()
    onOpenChange(false)
  }

  return (
    <AlertDialogContent>
      <AlertDialogHeader>
        <AlertDialogTitle>{title}</AlertDialogTitle>
        <AlertDialogDescription asChild>
          <div>{description}</div>
        </AlertDialogDescription>
      </AlertDialogHeader>
      {confirmText !== undefined && (
        <form
          className="grid gap-2"
          onSubmit={(event) => {
            event.preventDefault()
            submit()
          }}
        >
          <Label htmlFor="confirm-name">
            Type <code className="font-mono">{confirmText}</code> to confirm
          </Label>
          <Input
            id="confirm-name"
            className="font-mono"
            autoComplete="off"
            spellCheck={false}
            value={typed}
            onChange={(event) => setTyped(event.target.value)}
          />
        </form>
      )}
      <AlertDialogFooter>
        <AlertDialogCancel>Cancel</AlertDialogCancel>
        <Button
          type="button"
          variant={destructive ? 'destructive' : 'default'}
          disabled={!matches}
          onClick={submit}
        >
          {confirmLabel}
        </Button>
      </AlertDialogFooter>
    </AlertDialogContent>
  )
}

/** Generic confirmation; add `confirmText` for destructive drops that need the name typed. */
export function ConfirmDialog({ open, onOpenChange, ...body }: ConfirmDialogProps) {
  return (
    <AlertDialog open={open} onOpenChange={onOpenChange}>
      <ConfirmBody onOpenChange={onOpenChange} {...body} />
    </AlertDialog>
  )
}
