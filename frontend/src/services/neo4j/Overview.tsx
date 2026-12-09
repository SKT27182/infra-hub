import { Badge } from '@/components/ui/badge'
import { StatGrid } from '@/components/service-page/StatGrid'
import type { ServiceTabProps } from '@/components/service-page/ServicePage'
import { MetricStat } from '@/components/MetricStat'

function Chips({
  title,
  items,
  empty,
}: {
  title: string
  items: readonly string[]
  empty: string
}) {
  return (
    <section aria-label={title} className="space-y-2">
      <h2 className="text-base font-semibold">{title}</h2>
      {items.length === 0 ? (
        <p className="text-muted-foreground">{empty}</p>
      ) : (
        <ul className="flex flex-wrap gap-2">
          {items.map((item) => (
            <li key={item}>
              <Badge variant="secondary" className="font-mono">
                {item}
              </Badge>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

export function Neo4jOverview({ info }: ServiceTabProps<'neo4j'>) {
  return (
    <div className="space-y-6">
      <StatGrid>
        <MetricStat label="Nodes" value={info.node_count} />
        <MetricStat label="Relationships" value={info.relationship_count} />
        <MetricStat label="Labels" value={info.labels.length} />
        <MetricStat label="Relationship types" value={info.relationship_types.length} />
      </StatGrid>
      <Chips
        title="Labels"
        items={info.labels}
        empty="No labels yet. They appear after you create nodes."
      />
      <Chips
        title="Relationship types"
        items={info.relationship_types}
        empty="No relationship types yet."
      />
    </div>
  )
}
