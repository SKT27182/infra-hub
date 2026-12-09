// @vitest-environment jsdom
import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { PostgresResult } from './Query'

const base = { database: 'shop', truncated: false, truncation_reason: null }

describe('PostgresResult', () => {
  it('renders rows with a count and null markers', () => {
    render(
      <PostgresResult
        result={{
          ...base,
          command: null,
          row_count: 2,
          columns: ['id', 'note'],
          rows: [
            { id: 1, note: 'first' },
            { id: 2, note: null },
          ],
        }}
      />,
    )
    expect(screen.getByRole('columnheader', { name: 'id' })).toBeTruthy()
    expect(screen.getByText('first')).toBeTruthy()
    expect(screen.getByText('null')).toBeTruthy()
    expect(screen.getByText(/rows from/)).toBeTruthy()
  })

  it('shows the command tag for statements without rows', () => {
    render(
      <PostgresResult
        result={{ ...base, command: 'CREATE TABLE', row_count: 0, columns: [], rows: [] }}
      />,
    )
    expect(screen.getByText('CREATE TABLE')).toBeTruthy()
    expect(screen.queryByRole('table')).toBeNull()
  })

  it('says when no rows were returned', () => {
    render(
      <PostgresResult
        result={{ ...base, command: null, row_count: 0, columns: ['a'], rows: [] }}
      />,
    )
    expect(screen.getByText('No rows returned.')).toBeTruthy()
  })

  it('shows the truncation notice and marks long cells', () => {
    const long = 'x'.repeat(300)
    render(
      <PostgresResult
        result={{
          ...base,
          truncated: true,
          truncation_reason: 'row limit (500)',
          command: null,
          row_count: 500,
          columns: ['v'],
          rows: [{ v: long }],
        }}
      />,
    )
    expect(screen.getByText(/Showing the first 500 rows/)).toBeTruthy()
    expect(screen.getByText(/x…$/)).toBeTruthy()
  })
})
