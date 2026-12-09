import { StatGrid } from '@/components/service-page/StatGrid'
import type { ServiceTabProps } from '@/components/service-page/ServicePage'
import { MetricStat } from '@/components/MetricStat'

function formatUptime(seconds: number): string {
  const days = Math.floor(seconds / 86400)
  const hours = Math.floor((seconds % 86400) / 3600)
  const minutes = Math.floor((seconds % 3600) / 60)
  if (days > 0) return `${days}d ${hours}h`
  if (hours > 0) return `${hours}h ${minutes}m`
  return `${minutes}m`
}

export function RedisOverview({ info }: ServiceTabProps<'redis'>) {
  return (
    <StatGrid>
      <MetricStat label="Keys" value={info.total_keys} />
      <MetricStat label="Memory used" value={info.memory.used} />
      <MetricStat label="Peak memory" value={info.memory.peak} />
      <MetricStat label="Connected clients" value={info.connected_clients} />
      <MetricStat label="Blocked clients" value={info.blocked_clients} />
      <MetricStat label="Uptime" value={formatUptime(info.uptime_seconds)} />
      <MetricStat label="Server version" value={info.redis_version} />
    </StatGrid>
  )
}
