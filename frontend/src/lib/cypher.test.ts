import { describe, expect, it } from 'vitest'
import { isWriteCypher, labelQuery, relationshipQuery } from './cypher'

describe('isWriteCypher', () => {
  it.each([
    'CREATE (n:Person {name: "a"})',
    '  merge (n:Person {id: 1})',
    'MATCH (n) DETACH DELETE n',
    'MATCH (n) SET n.x = 1',
    'MATCH (n) REMOVE n.x',
    'DROP INDEX person_idx',
    'MATCH (n) FOREACH (x IN [1] | SET n.y = x)',
    'LOAD CSV FROM "file:///a.csv" AS row RETURN row',
    '// note\nCREATE (n)',
    'MATCH (n) WHERE n.ok RETURN n UNION CREATE (m) RETURN m',
    'CALL apoc.periodic.iterate("MATCH (n) RETURN n", "DELETE n", {})',
    'CALL dbms.killQuery("q")',
    'CALL db.labels(); CREATE (n)',
    'PROFILE MATCH (n) RETURN n',
    'SHOW INDEXES',
    'USE neo4j MATCH (n) RETURN n',
  ])('flags %j', (query) => {
    expect(isWriteCypher(query)).toBe(true)
  })

  it.each([
    'MATCH (n) RETURN n LIMIT 25',
    'MATCH (n:Create) RETURN n',
    'MATCH (n) RETURN n.set, n.delete',
    "MATCH (n) WHERE n.name = 'DELETE ME' RETURN n",
    '// CREATE (n)\nMATCH (n) RETURN n',
    '/* SET x */ MATCH (n) RETURN n',
    'MATCH (n:`Set`) RETURN n',
    'CALL db.labels()',
    'CALL db.relationshipTypes() YIELD relationshipType RETURN relationshipType',
    'CALL db.schema.visualization()',
    'OPTIONAL MATCH (n) RETURN n',
    'UNWIND [1, 2] AS x RETURN x',
    'WITH 1 AS x RETURN x',
    'EXPLAIN MATCH (n) RETURN n',
    'CALL { MATCH (n) RETURN n LIMIT 1 } RETURN 1',
    '',
  ])('does not flag %j', (query) => {
    expect(isWriteCypher(query)).toBe(false)
  })

  it('builds starter queries with escaped identifiers', () => {
    expect(labelQuery('Person')).toBe('MATCH (n:`Person`) RETURN n LIMIT 25')
    expect(relationshipQuery('KNOWS')).toBe('MATCH (a)-[r:`KNOWS`]->(b) RETURN a, r, b LIMIT 25')
    expect(labelQuery('we`ird')).toContain('`we``ird`')
  })
})
