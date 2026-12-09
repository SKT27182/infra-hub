import { ServicePage, type ServiceDefinition } from '@/components/service-page/ServicePage'
import { qdrantConnect } from '@/lib/connect'
import { QdrantOverview } from './Overview'
import { QdrantQuery } from './Query'

const definition: ServiceDefinition<'qdrant'> = {
  name: 'qdrant',
  queryLabel: 'Points',
  stoppedHint: 'browse its collections',
  Overview: QdrantOverview,
  Query: QdrantQuery,
  connect: qdrantConnect,
}

export default function QdrantPage() {
  return <ServicePage definition={definition} />
}
