import { ServicePage, type ServiceDefinition } from '@/components/service-page/ServicePage'
import { redisConnect } from '@/lib/connect'
import { RedisOverview } from './Overview'
import { RedisQuery } from './Query'

const definition: ServiceDefinition<'redis'> = {
  name: 'redis',
  queryLabel: 'Commands',
  stoppedHint: 'see its keys and run commands',
  Overview: RedisOverview,
  Query: RedisQuery,
  connect: redisConnect,
}

export default function RedisPage() {
  return <ServicePage definition={definition} />
}
