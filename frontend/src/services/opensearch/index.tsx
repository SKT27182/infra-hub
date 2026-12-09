import { ServicePage, type ServiceDefinition } from '@/components/service-page/ServicePage'
import { opensearchConnect } from '@/lib/connect'
import { OpenSearchOverview } from './Overview'
import { OpenSearchQuery } from './Query'

const definition: ServiceDefinition<'opensearch'> = {
  name: 'opensearch',
  queryLabel: 'Search',
  stoppedHint: 'browse its indices',
  Overview: OpenSearchOverview,
  Query: OpenSearchQuery,
  connect: opensearchConnect,
}

export default function OpenSearchPage() {
  return <ServicePage definition={definition} />
}
