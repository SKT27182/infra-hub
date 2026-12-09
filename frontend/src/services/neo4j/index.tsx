import { ServicePage, type ServiceDefinition } from '@/components/service-page/ServicePage'
import { neo4jConnect } from '@/lib/connect'
import { Neo4jOverview } from './Overview'
import { Neo4jQuery } from './Query'

const definition: ServiceDefinition<'neo4j'> = {
  name: 'neo4j',
  queryLabel: 'Cypher',
  stoppedHint: 'explore its graph',
  Overview: Neo4jOverview,
  Query: Neo4jQuery,
  connect: neo4jConnect,
}

export default function Neo4jPage() {
  return <ServicePage definition={definition} />
}
