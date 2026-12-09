// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { RedisQuery } from './Query'

function envelope(status: number, code: string, message: string): Response {
  return new Response(JSON.stringify({ error: { code, message, request_id: 'req-1' } }), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function ok(result: unknown): Response {
  return new Response(JSON.stringify({ result }), {
    status: 200,
    headers: { 'Content-Type': 'application/json' },
  })
}

function setup(fetchMock: ReturnType<typeof vi.fn>) {
  vi.stubGlobal('fetch', fetchMock)
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { mutations: { retry: false } } })}
    >
      <RedisQuery />
    </QueryClientProvider>,
  )
}

const sentBody = (fetchMock: ReturnType<typeof vi.fn>, call: number) =>
  JSON.parse((fetchMock.mock.calls[call][1] as RequestInit).body as string) as Record<
    string,
    unknown
  >

afterEach(() => vi.unstubAllGlobals())

describe('RedisQuery', () => {
  it('sends the tokenized command and args', async () => {
    const fetchMock = vi.fn(async () => ok('OK'))
    setup(fetchMock)
    const input = screen.getByLabelText('Redis command')
    await userEvent.clear(input)
    await userEvent.type(input, `SET "my key" 'a b'{Enter}`)
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1))
    expect(sentBody(fetchMock, 0)).toEqual({
      command: 'SET',
      args: ['my key', 'a b'],
      confirm: false,
    })
    expect(await screen.findByText(/OK/)).toBeTruthy()
  })

  it('asks before a destructive command and resends with confirm: true', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(envelope(409, 'confirmation_required', 'This command is destructive.'))
      .mockResolvedValueOnce(ok('OK'))
    setup(fetchMock)
    const input = screen.getByLabelText('Redis command')
    await userEvent.clear(input)
    await userEvent.type(input, 'FLUSHDB{Enter}')

    expect(await screen.findByText('Run FLUSHDB?')).toBeTruthy()
    expect(screen.getByText('This command is destructive.')).toBeTruthy()
    expect(fetchMock).toHaveBeenCalledTimes(1)

    await userEvent.click(screen.getByRole('button', { name: 'Run FLUSHDB' }))
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2))
    expect(sentBody(fetchMock, 1)).toEqual({ command: 'FLUSHDB', args: [], confirm: true })
  })

  it('explains blocked commands', async () => {
    setup(
      vi.fn(async () =>
        envelope(
          422,
          'invalid_input',
          'This blocking or streaming command is not supported in the console',
        ),
      ),
    )
    const input = screen.getByLabelText('Redis command')
    await userEvent.clear(input)
    await userEvent.type(input, 'MONITOR{Enter}')
    expect(await screen.findByText('Infra Hub did not run this command')).toBeTruthy()
    expect(screen.getByText(/BLPOP/)).toBeTruthy()
    expect(screen.getByText(/Request ID req-1/)).toBeTruthy()
  })

  it('reports an unclosed quote without calling the server', async () => {
    const fetchMock = vi.fn()
    setup(fetchMock)
    const input = screen.getByLabelText('Redis command')
    await userEvent.clear(input)
    await userEvent.type(input, 'SET k "oops{Enter}')
    expect((await screen.findByRole('alert')).textContent).toMatch(/Unclosed double quote/)
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('recalls earlier commands with the arrow keys and labels binary replies', async () => {
    const fetchMock = vi.fn(async () => ok({ base64: 'AAEC' }))
    setup(fetchMock)
    const input = screen.getByLabelText('Redis command')
    await userEvent.clear(input)
    await userEvent.type(input, 'GET bin{Enter}')
    expect(await screen.findByText('1 binary value')).toBeTruthy()
    await userEvent.clear(input)
    await userEvent.type(input, '{ArrowUp}')
    expect((input as HTMLInputElement).value).toBe('GET bin')
  })
})
