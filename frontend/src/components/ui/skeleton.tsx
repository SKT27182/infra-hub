import { cn } from '@/lib/utils'

/** Static placeholder block; loading states do not animate. */
function Skeleton({ className, ...props }: React.ComponentProps<'div'>) {
  return (
    <div
      data-slot="skeleton"
      aria-hidden="true"
      className={cn('bg-muted rounded-md', className)}
      {...props}
    />
  )
}

export { Skeleton }
