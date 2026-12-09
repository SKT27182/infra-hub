import { ServicePage, type ServiceDefinition } from '@/components/service-page/ServicePage'
import { rustfsConnect } from '@/lib/connect'
import { RustFSOverview } from './Overview'
import { RustFSQuery } from './Query'

const definition: ServiceDefinition<'rustfs'> = {
  name: 'rustfs',
  queryLabel: 'Objects',
  stoppedHint: 'browse its buckets',
  Overview: RustFSOverview,
  Query: RustFSQuery,
  connect: rustfsConnect,
}

export default function RustFSPage() {
  return <ServicePage definition={definition} />
}
