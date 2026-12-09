/** "Does this Cypher change the graph?" heuristic; like the SQL check it errs toward asking. */

const WRITE_KEYWORDS =
  /(?<![.:$`\w])(CREATE|MERGE|DELETE|DETACH|SET|REMOVE|DROP|FOREACH|LOAD)(?![\w`])/i
/** Statements may only start with a read clause (EXPLAIN plans without running). */
const READ_START = /^\s*(EXPLAIN\s+)?(MATCH|OPTIONAL\s+MATCH|RETURN|WITH|UNWIND|CALL)(?![\w`])/i
/** The only procedures treated as reads; any other CALL is confirmed. */
const READ_PROCEDURES =
  /\bCALL\s+(db\.(labels|relationshipTypes|propertyKeys|indexes|constraints|schema\.\w+)|dbms\.components)\s*\(\s*\)/gi
const CALL_SUBQUERY = /\bCALL\s*\{/gi

function stripNoise(cypher: string): string {
  return cypher
    .replace(/\/\*[\s\S]*?(\*\/|$)/g, ' ')
    .replace(/\/\/[^\n]*/g, ' ')
    .replace(/'(?:[^'\\]|\\.)*'/g, "''")
    .replace(/"(?:[^"\\]|\\.)*"/g, '""')
    .replace(/`[^`]*`/g, '``')
}

function statementNeedsConfirmation(statement: string): boolean {
  if (statement.trim() === '') return false
  if (!READ_START.test(statement)) return true
  if (WRITE_KEYWORDS.test(statement)) return true
  const withoutReads = statement.replace(READ_PROCEDURES, ' ').replace(CALL_SUBQUERY, ' ')
  return /\bCALL\b/i.test(withoutReads)
}

/** True when the Cypher should be confirmed before it runs (confirm by default). */
export function isWriteCypher(cypher: string): boolean {
  return stripNoise(cypher).split(';').some(statementNeedsConfirmation)
}

/** Starter queries for the label and relationship-type chips. */
export function labelQuery(label: string): string {
  return `MATCH (n:\`${label.replace(/`/g, '``')}\`) RETURN n LIMIT 25`
}

export function relationshipQuery(type: string): string {
  return `MATCH (a)-[r:\`${type.replace(/`/g, '``')}\`]->(b) RETURN a, r, b LIMIT 25`
}
