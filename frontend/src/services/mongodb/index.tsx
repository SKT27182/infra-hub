import { ServicePage, type ServiceDefinition } from '@/components/service-page/ServicePage'
import { mongoConnect } from '@/lib/connect'
import { MongoOverview } from './Overview'
import { MongoQuery } from './Query'

const definition: ServiceDefinition<'mongodb'> = {
  name: 'mongodb',
  queryLabel: 'Documents',
  stoppedHint: 'browse its databases',
  Overview: MongoOverview,
  Query: MongoQuery,
  connect: mongoConnect,
}

export default function MongoDBPage() {
  return <ServicePage definition={definition} />
}
