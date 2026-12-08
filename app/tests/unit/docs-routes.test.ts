import { existsSync } from 'node:fs'
import { afterEach, describe, expect, it, vi } from 'vitest'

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
