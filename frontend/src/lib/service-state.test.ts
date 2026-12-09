import { describe, expect, it } from 'vitest'
import { availableActions, summarizeServices, type LampState } from './service-state'

const svc = (displayName: string, state: LampState) => ({ displayName, state })
const seven = (overrides: Record<number, LampState> = {}) =>
  ['PostgreSQL', 'Redis', 'MongoDB', 'Qdrant', 'RustFS', 'Neo4j', 'OpenSearch'].map((name, i) =>
    svc(name, overrides[i] ?? 'running'),
  )

describe('summarizeServices', () => {
  it('says everything is running', () => {
    expect(summarizeServices(seven())).toBe('All 7 services are running.')
  })

  it('names the one stopped service', () => {
    expect(summarizeServices(seven({ 4: 'stopped' }))).toBe(
      '6 of 7 services running. RustFS is stopped.',
    )
  })

  it('groups several problems', () => {
    expect(summarizeServices(seven({ 3: 'stopped', 4: 'stopped', 1: 'unhealthy' }))).toBe(
      '4 of 7 services running. Qdrant and RustFS are stopped. Redis is unhealthy.',
    )
  })

  it('reports Docker being unavailable', () => {
    const all = seven().map((s) => ({ ...s, state: 'unavailable' as const }))
    expect(summarizeServices(all)).toBe(
      'Docker is unavailable — start Docker and this page will recover.',
    )
  })

  it('handles an empty list', () => {
    expect(summarizeServices([])).toBe('No services found.')
  })
})

describe('availableActions', () => {
  it('offers start for stopped and stop plus restart for running', () => {
    expect(availableActions('stopped')).toEqual(['start'])
    expect(availableActions('running')).toEqual(['stop', 'restart'])
    expect(availableActions('starting')).toEqual([])
  })
})
