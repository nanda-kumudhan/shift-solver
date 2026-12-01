import { afterEach, expect, it, vi } from 'vitest'
import { api, ApiError } from './client'
import { initial } from '../test/fixtures'
afterEach(() => vi.unstubAllGlobals())
it('reads typed version JSON', async () => {
  vi.stubGlobal(
    'fetch',
    vi
      .fn()
      .mockResolvedValue(
        new Response(JSON.stringify(initial), { headers: { 'Content-Type': 'application/json' } }),
      ),
  )
  expect((await api.version('one')).id).toBe(initial.id)
})
it('preserves structured conflicts without retrying the mutation', async () => {
  const fetch = vi
    .fn()
    .mockResolvedValue(
      new Response(
        JSON.stringify({
          error: { code: 'stale_proposal', message: 'Source changed', details: [] },
        }),
        { status: 409 },
      ),
    )
  vi.stubGlobal('fetch', fetch)
  await expect(api.approve(initial)).rejects.toMatchObject({
    code: 'stale_proposal',
    status: 409,
    message: 'Source changed',
  })
  expect(fetch).toHaveBeenCalledTimes(1)
})
it('reports network and misconfigured proxy responses', async () => {
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('network')))
  await expect(api.ready()).rejects.toBeInstanceOf(ApiError)
  vi.stubGlobal(
    'fetch',
    vi
      .fn()
      .mockResolvedValue(new Response('<html/>', { headers: { 'Content-Type': 'text/html' } })),
  )
  await expect(api.ready()).rejects.toMatchObject({ code: 'invalid_response' })
})
