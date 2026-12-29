import { existsSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { docsPaths } from '../../modules/docs/paths'
import { ASSET_IMAGES, docsRedirect } from '../../shared/utils/docs-redirects'

// The addresses of Read the Docs (GH-3419): `/docs/<path>.html` is the page without it, what Sphinx published that the app has no counterpart of is the
// documentation's home, and the images lead to the app's own files or to the page that replaced them. The table is `shared/utils/docs-redirects.ts`; `docs-cutover.test.ts` holds it to every page
// of `docs/`.

describe('the old addresses of the documentation', () => {
  it.each([
    ['/docs/usage/restapi.html', '/docs/usage/restapi'],
    ['/docs/usage/index.html', '/docs/usage'],
    ['/docs/index.html', '/docs'],
    ['/docs/data/provider/dwd/observation/10_minutes.html', '/docs/data/provider/dwd/observation/10_minutes'],
    ['/docs/data/provider/index.html', '/docs/data/provider'],
    ['/docs/changelog.html', '/docs/changelog'],
    // the query of an old address is dropped, and the fragment never reaches the server
    ['/docs/usage/restapi.html?highlight=cors', '/docs/usage/restapi'],
    ['/docs/search.html?q=frost', '/docs'],
  ])('sends the page %s to %s', (path, to) => {
    expect(docsRedirect(path)).toBe(to)
  })

  // the river networks were removed (GH-5282): every address of their pages leads to the passage that says where river data is now
  it.each([
    'data/provider/wsv',
    'data/provider/wsv/index.html',
    'data/provider/wsv/pegel/1_minute',
    'data/provider/ea/hydrology/daily.html',
    'data/provider/eaufrance/hubeau',
    'data/provider/imgw/hydrology/monthly',
    'data/time_reference/wsv',
    'data/time_reference/ea.html',
    'data/time_reference/eaufrance',
  ])('sends the removed page %s to the passage on river data', (path) => {
    expect(docsRedirect(`/docs/${path}`)).toBe('/docs/data/overview#river-data')
    expect(docsRedirect(`/docs/${path.replace(/\.html$/, '')}.md`)).toBe('/docs/data/overview.md')
  })

  it.each(['data/provider/eccc', 'data/provider/imgw', 'data/provider/imgw/meteorology/daily', 'data/time_reference/eccc'])('leaves %s alone', (path) => {
    expect(docsRedirect(`/docs/${path}`)).toBeNull()
  })

  // the one page of the web app was divided among the pages of the Web app section (GH-4672): its address, as Read the Docs sent it and as the
  // app had it, is the overview, which leads an old anchor on to the page that has the heading now (`docs-moved.test.ts`)
  it.each([
    ['/docs/usage/app', '/docs/web-app'],
    ['/docs/usage/app.html', '/docs/web-app'],
    ['/docs/usage/app.html?highlight=cors', '/docs/web-app'],
    ['/docs/usage/app.md', '/docs/web-app.md'],
  ])('sends the page that was divided, %s, to %s', (path, to) => {
    expect(docsRedirect(path)).toBe(to)
  })

  it.each([
    '/docs/usage/application',
    '/docs/usage/app/extra',
    '/docs/web-app',
  ])('leaves %s alone, which is not that page', (path) => {
    expect(docsRedirect(path)).toBeNull()
  })

  it.each([
    '/docs/genindex.html',
    '/docs/search.html',
    '/docs/py-modindex.html',
    '/docs/404.html',
    '/docs/objects.inv',
    '/docs/searchindex.js',
    '/docs/.buildinfo',
    '/docs/_sources/usage/restapi.md',
    '/docs/_sources/index.md',
    '/docs/_sources',
    '/docs/apidocs/index.html',
    '/docs/apidocs/wetterdienst/wetterdienst.core.html',
    '/docs/apidocs',
    '/docs/_static/basic.css',
    '/docs/_static/scripts/bootstrap.js',
    '/docs/_static/styles/theme.css',
    '/docs/_images/not-there.png',
    // the picture of the docs home that was a file of `docs/assets` is the app's live `/stripes.svg` now (GH-4586)
    '/docs/_images/readme-stripes.png',
    '/docs/_static/images/logo_binder.svg',
  ])('sends %s, which the app has no counterpart of, to the home of the documentation', (path) => {
    expect(docsRedirect(path)).toBe('/docs')
  })

  it.each([
    ['/docs/_images/interpolation.png', '/docs/usage/interpolation'],
    ['/docs/_images/summary.png', '/docs/usage/interpolation/method'],
    ['/docs/_static/icon.svg', '/icon.svg'],
    ['/_doc-assets/interpolation.png', '/docs/usage/interpolation'],
    ['/_doc-assets/summary.png', '/docs/usage/interpolation/method'],
    ['/_doc-assets/logo.png', '/icon.svg'],
    ['/_doc-assets/social-preview.png', '/og-image.png'],
  ])('sends the image %s to %s', (path, to) => {
    expect(docsRedirect(path)).toBe(to)
  })

  it('leads every image to a page of the documentation or a file of the app', () => {
    for (const to of Object.values(ASSET_IMAGES)) {
      const file = to.startsWith('/docs/') ? `${docsPaths().source}/${to.slice('/docs/'.length)}.md` : fileURLToPath(new URL(`../../public${to}`, import.meta.url))
      expect(existsSync(file), to).toBe(true)
    }
  })

  it.each([
    '/docs',
    '/docs/',
    '/docs/usage/restapi',
    '/docs/usage/restapi.md',
    '/docs.md',
    '/docs/rest-api/reference',
    '/docs-navigation.json',
    '/docs-search.json',
    '/_doc-assets/not-there.png',
    '/_doc-assets/constructor',
    '/explorer',
    '/index.html',
    '/usage/restapi.html',
    '/documentation/usage.html',
    '/',
  ])('leaves %s alone', (path) => {
    expect(docsRedirect(path)).toBeNull()
  })

  it('leads nowhere but into the documentation, whatever the path holds', () => {
    for (const path of ['/docs//evil.example/x.html', '/docs/..%2f..%2fx.html', '/docs/%0d%0aSet-Cookie:%20a=b.html', '/docs/\\evil.example.html', '/docs/_static//evil.example']) {
      const to = docsRedirect(path)
      expect(to, path).toMatch(/^\/docs(?:\/|$)/)
      expect(to, path).not.toMatch(/[\r\n]/)
    }
  })
})

describe('the middleware of the old addresses', () => {
  const file = '../../server/middleware/docs-redirects'

  afterEach(() => {
    vi.unstubAllGlobals()
    vi.resetModules()
  })

  async function answer(path: string, method = 'GET') {
    const redirect = vi.fn((_event: unknown, to: string, code: number) => ({ to, code }))
    vi.stubGlobal('defineEventHandler', (handler: unknown) => handler)
    vi.stubGlobal('sendRedirect', redirect)
    const { default: handler } = await import(file)
    return (handler as (event: unknown) => unknown)({ path, method })
  }

  it('answers a GET and a HEAD with a 301 to the page, which a browser takes with the fragment it asked for', async () => {
    expect(await answer('/docs/usage/restapi.html')).toEqual({ to: '/docs/usage/restapi', code: 301 })
    expect(await answer('/docs/genindex.html', 'HEAD')).toEqual({ to: '/docs', code: 301 })
  })

  it('answers nothing else, and nothing for another method', async () => {
    expect(await answer('/docs/usage/restapi')).toBeUndefined()
    expect(await answer('/explorer')).toBeUndefined()
    expect(await answer('/docs/usage/restapi.html', 'POST')).toBeUndefined()
  })
})
