import { ServicePage, type ServiceDefinition } from '@/components/service-page/ServicePage'
import { postgresConnect } from '@/lib/connect'
import { PostgresOverview } from './Overview'
import { PostgresQuery } from './Query'

const definition: ServiceDefinition<'postgres'> = {
  name: 'postgres',
  queryLabel: 'SQL',
  stoppedHint: 'browse its databases',
  Overview: PostgresOverview,
  Query: PostgresQuery,
  connect: postgresConnect,
}

export default function PostgresPage() {
  return <ServicePage definition={definition} />
}
