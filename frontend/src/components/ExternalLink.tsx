import { ExternalLink as ExternalLinkIcon } from 'lucide-react'
import type { VariantProps } from 'class-variance-authority'
import { buttonVariants } from '@/components/ui/button'
import { cn } from '@/lib/utils'

interface ExternalLinkProps extends React.ComponentProps<'a'> {
  href: string
  /** Style the link as a button; omit for an inline text link. */
  variant?: VariantProps<typeof buttonVariants>['variant']
  size?: VariantProps<typeof buttonVariants>['size']
}

/** Every link that leaves the app: new tab, no opener, announced as external. */
export function ExternalLink({
  href,
  variant,
  size,
  className,
  children,
  ...props
}: ExternalLinkProps) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className={cn(
        variant
          ? buttonVariants({ variant, size })
          : 'inline-flex items-center gap-1 text-primary underline-offset-4 hover:underline',
        className,
      )}
      {...props}
    >
      {children}
      <ExternalLinkIcon className="size-3.5 shrink-0" aria-hidden="true" />
      <span className="sr-only"> (opens in a new tab)</span>
    </a>
  )
}
