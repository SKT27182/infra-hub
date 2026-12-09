import { describe, expect, it } from 'vitest'
import cases from './resource-name-cases.json'
import { checkBucketName, checkDatabaseName } from './resource-names'

describe('database names (cases shared with the backend validators)', () => {
  it.each(cases.database.valid)('accepts %j', (name) => {
    expect(checkDatabaseName(name)).toBeNull()
  })
  it.each(cases.database.invalid)('rejects %j with a rule', (name) => {
    expect(checkDatabaseName(name)).toEqual(expect.any(String))
  })
  it('names the rule that failed', () => {
    expect(checkDatabaseName('')).toMatch(/Enter a name/)
    expect(checkDatabaseName('1db')).toMatch(/Start with a letter/)
    expect(checkDatabaseName('a b')).toMatch(/letters, digits/)
    expect(checkDatabaseName('a'.repeat(64))).toMatch(/63/)
  })
})

describe('bucket names (cases shared with the backend validators)', () => {
  it.each(cases.bucket.valid)('accepts %j', (name) => {
    expect(checkBucketName(name)).toBeNull()
  })
  it.each(cases.bucket.invalid)('rejects %j with a rule', (name) => {
    expect(checkBucketName(name)).toEqual(expect.any(String))
  })
  it('names the rule that failed', () => {
    expect(checkBucketName('ab')).toMatch(/3 to 63/)
    expect(checkBucketName('ABC')).toMatch(/lowercase/)
    expect(checkBucketName('abc-')).toMatch(/Start and end/)
    expect(checkBucketName('a..b')).toMatch(/dot/)
    expect(checkBucketName('10.0.0.1')).toMatch(/IP address/)
  })
})
