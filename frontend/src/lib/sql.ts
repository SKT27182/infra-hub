/**
 * "Does this statement need confirmation?" check used before running SQL. It confirms by
 * DEFAULT and skips the dialog only for statements that start with a read-only keyword, contain
 * no write keyword and call no known side-effecting function. A false positive costs one click;
 * a false negative could run a write unprompted. Comments, string literals and quoted
 * identifiers are ignored.
 */

/** Statements that may be read-only; everything else (ANALYZE, SET, CALL, ...) is confirmed. */
const READ_FIRST = new Set(['SELECT', 'WITH', 'SHOW', 'EXPLAIN', 'TABLE', 'VALUES'])
const WRITE_ANYWHERE = new Set(['INSERT', 'UPDATE', 'DELETE', 'MERGE', 'INTO'])
const EXPLAIN_EXECUTES = new Set(['ANALYZE', 'ANALYSE'])
/** Functions that change state (or run arbitrary SQL) even inside a SELECT. */
const SIDE_EFFECT_FUNCTIONS = new Set([
  'SETVAL',
  'NEXTVAL',
  'SET_CONFIG',
  'LOWRITE',
  'LOREAD',
  'LOCREAT',
  'LOIMPORT',
  'LOEXPORT',
  'LOOPEN',
  'LOCLOSE',
  'LOUNLINK',
  'QUERY_TO_XML',
  'QUERY_TO_XML_AND_XMLSCHEMA',
  'CURSOR_TO_XML',
  'PG_NOTIFY',
  'PG_PROMOTE',
])
const SIDE_EFFECT_PREFIXES = [
  'LO_',
  'DBLINK',
  'PG_ADVISORY_',
  'PG_TERMINATE_',
  'PG_CANCEL_',
  'PG_RELOAD_',
  'PG_ROTATE_',
  'PG_SWITCH_',
  'PG_CREATE_',
  'PG_DROP_',
  'PG_REPLICATION_',
  'PG_STAT_RESET',
  'PG_FILE_',
  'PG_READ_',
  'PG_LS_',
  'PG_EXPORT_',
  'PG_IMPORT_',
  'PG_BACKUP_',
  'PG_START_',
  'PG_STOP_',
  'PG_WAL_REPLAY_',
  'PG_LOG_BACKEND',
]

function stripNoise(sql: string): string {
  return sql
    .replace(/\/\*[\s\S]*?(\*\/|$)/g, ' ')
    .replace(/--[^\n]*/g, ' ')
    .replace(/'(?:[^']|'')*'/g, "''")
    .replace(/\$([A-Za-z_]*)\$[\s\S]*?\$\1\$/g, "''")
    .replace(/"(?:[^"]|"")*"/g, '""')
}

function hasSideEffects(words: string[]): boolean {
  return words.some(
    (word) =>
      SIDE_EFFECT_FUNCTIONS.has(word) ||
      SIDE_EFFECT_PREFIXES.some((prefix) => word.startsWith(prefix)),
  )
}

function statementNeedsConfirmation(statement: string): boolean {
  const words = statement.toUpperCase().match(/[A-Z_][A-Z0-9_$]*/g) ?? []
  const first = words[0]
  if (!first) return false
  if (!READ_FIRST.has(first)) return true
  const rest = words.slice(1)
  if (rest.some((word) => WRITE_ANYWHERE.has(word))) return true
  if (first === 'EXPLAIN' && rest.some((word) => EXPLAIN_EXECUTES.has(word))) return true
  // A quoted function name ("nextval"(...)) cannot be checked: ask.
  if (/""\s*\(/.test(statement)) return true
  return hasSideEffects(words)
}

/** True when the SQL should be confirmed before it runs (every statement is checked). */
export function isWriteStatement(sql: string): boolean {
  return stripNoise(sql).split(';').some(statementNeedsConfirmation)
}
