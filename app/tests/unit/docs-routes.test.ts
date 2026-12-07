import { existsSync } from 'node:fs'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LLMS_SITE } from '../../shared/utils/docs-llms'

// The server's routes of the documentation (GH-3419): Nuxt Content's query route is not answered, and Swagger UI is at
// `/docs/rest-api/reference`; `/docs` is the documentation's home, a page of the app, not a route of the server.

type Handler = (event: unknown) => unknown

function stubNitro() {
  vi.stubGlobal('defineEventHandler', (handler: unknown) => handler)
  vi.stubGlobal('createError', (options: { statusCode: number }) => Object.assign(new Error('error'), options))
}

async function answer(file: string, path: string, method = 'GET') {
  const { default: handler } = await import(/* @vite-ignore */ file)
  try {
    return await (handler as Handler)({ path, method })
  }
  catch (error) {
    return error
  }
}

afterEach(() => {
  vi.unstubAllGlobals()
  vi.resetModules()
})

describe('the routes of nuxt content', () => {
  const file = '../../server/middleware/content-routes'

  it.each([
    '/__nuxt_content/docs/query',
    '/__nuxt_content/docs/query?v=1',
    '/__nuxt_content/docs/query/',
    '/__nuxt_content/other/query',
    '/__nuxt_content/preview',
    '/__nuxt_content/docs/sql_dump.txt/../query',
  ])('answers %s with a 404', async (path) => {
    stubNitro()
    expect(await answer(file, path, 'POST')).toMatchObject({ statusCode: 404 })
    expect(await answer(file, path, 'GET')).toMatchObject({ statusCode: 404 })
  })

  it.each([
    '/__nuxt_content/docs/sql_dump.txt',
    '/__nuxt_content/docs/sql_dump.txt?v=v3.5.0--abc',
    '/docs/usage/restapi',
    '/api/values',
    '/docs/query',
    '/',
  ])('lets %s through', async (path) => {
    stubNitro()
    expect(await answer(file, path)).toBeUndefined()
  })
})

describe('swagger UI', () => {
  it('is at /docs/rest-api/reference, and /docs is no route of the server', async () => {
    stubNitro()
    const reference = await import('../../server/routes/docs/rest-api/reference')
    // the home of the documentation is `pages/docs/[...slug].vue`: a file of the server at `/docs` would answer in its place
    expect(existsSync(new URL('../../server/routes/docs.ts', import.meta.url))).toBe(false)
    const setHeader = vi.fn()
    vi.stubGlobal('setResponseHeader', setHeader)
    const page = await (reference.default as unknown as Handler)({}) as string
    expect(page).toContain('<div id="swagger-ui">')
    expect(page).toContain('/_swagger-ui/swagger-ui-bundle.js')
    expect(setHeader).toHaveBeenCalledWith({}, 'content-type', 'text/html; charset=utf-8')
  })
})

describe('llms.txt and llms-full.txt', () => {
  function stubServer(files: Record<string, string | Uint8Array | undefined>, siteUrl: string) {
    stubNitro()
    const headers: Record<string, string> = {}
    vi.stubGlobal('setResponseHeader', (_event: unknown, name: string, value: string) => {
      headers[name] = value
    })
    vi.stubGlobal('useRuntimeConfig', () => ({ public: { siteUrl } }))
    vi.stubGlobal('useStorage', () => ({ getItem: async (name: string) => files[name] }))
    return headers
  }

  it('answers the file of the build as plain text, with the address of the instance where the build wrote its stand-in', async () => {
    const headers = stubServer({ 'llms.txt': `- [A](${LLMS_SITE}/docs/a.md)\nsee ${LLMS_SITE}/llms-full.txt\n` }, 'https://weather.example/')
    const { default: handler } = await import('../../server/routes/llms.txt')
    expect(await (handler as unknown as Handler)({})).toBe('- [A](https://weather.example/docs/a.md)\nsee https://weather.example/llms-full.txt\n')
    expect(headers['content-type']).toBe('text/plain; charset=utf-8')
    expect(headers['cache-control']).toBe('public, max-age=3600')
  })

  it('answers the hosted instance\'s address where the setting is empty, llms-full.txt from the bytes of the asset, and leaves an address the pages name as it is', async () => {
    stubServer({ 'llms-full.txt': new TextEncoder().encode(`<!-- ${LLMS_SITE}/docs.md -->\nhttps://wetterdienst.eobs.org/docs is where it runs`) }, '')
    const { default: handler } = await import('../../server/routes/llms-full.txt')
    expect(await (handler as unknown as Handler)({})).toBe('<!-- https://wetterdienst.eobs.org/docs.md -->\nhttps://wetterdienst.eobs.org/docs is where it runs')
  })

  it('answers a 404 where the server has no such file', async () => {
    stubServer({}, 'https://weather.example')
    const { default: handler } = await import('../../server/routes/llms.txt')
    await expect((handler as unknown as Handler)({})).rejects.toMatchObject({ statusCode: 404 })
  })
})
