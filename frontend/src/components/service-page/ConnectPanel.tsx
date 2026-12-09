import { Copy } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { CopyField } from '@/components/CopyField'
import { useCopy } from '@/hooks/useCopy'
import type { ConnectDetails } from '@/lib/connect'

/** How another project on this machine connects. Secrets appear only as variable references. */
export function ConnectPanel({
  details,
  displayName,
}: {
  details: ConnectDetails
  displayName: string
}) {
  const { copy } = useCopy()
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card>
        <CardHeader>
          <CardTitle>Connection details</CardTitle>
          <CardDescription>For projects on this machine that use {displayName}.</CardDescription>
        </CardHeader>
        <CardContent>
          <dl className="space-y-2">
            {details.facts.map((fact) => (
              <div key={fact.label} className="grid grid-cols-[9rem_1fr] items-center gap-2">
                <dt className="text-muted-foreground">{fact.label}</dt>
                <dd className="min-w-0">
                  <CopyField value={fact.value} label={fact.label} />
                </dd>
              </div>
            ))}
          </dl>
          <p className="mt-4 text-muted-foreground">{details.secretNote}</p>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Environment for your project</CardTitle>
          <CardDescription>
            Paste into the project&apos;s .env. Variables like {'${NAME}'} stay references to Infra
            Hub&apos;s .env; no secret is shown here.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-2">
          {details.envLines.map((line) => (
            <CopyField key={line} value={line} label="Line" wrap className="w-full" />
          ))}
          <Button
            variant="outline"
            size="sm"
            onClick={() => void copy(details.envLines.join('\n'), 'Environment snippet')}
          >
            <Copy /> Copy all lines
          </Button>
        </CardContent>
      </Card>
    </div>
  )
}
