import { expect, test } from '@playwright/test'
import { mockBackend } from './accessibility/mock-backend'
import { gotoWaitsForHydration } from './hydration'

// What a search engine and a link preview are told (GH-3497): the sitemap and robots.txt, the tags the server writes
// into the shell, and the page taking those tags over once its script has run, with none of them twice. The shell and
// the files are read without a browser (what a crawler that runs no script gets); the takeover needs one.

// the server's page is on the screen before the script has taken it over (GH-4668): `goto` returns when it has
gotoWaitsForHydration(test)

const HOST = 'https://wetterdienst.eobs.org'
// a German browser: the language of a page is the one of its URL, not the browser's (GH-4669, tests/e2e/locale-urls.spec.ts)
const GERMAN = { 'Accept-Language': 'de-DE,de;q=0.9' }

test.describe('the files', () => {
  test('serves a sitemap of the public pages, as XML, and not the widget', async ({ request }) => {
    const response = await request.get('/sitemap.xml')
    expect(response.status()).toBe(200)
    expect(response.headers()['content-type']).toContain('application/xml')

    const body = await response.text()
    const locs = [...body.matchAll(/<loc>([^<]+)<\/loc>/g)].map(match => match[1])
    expect(locs).toContain(`${HOST}/`)
    expect(locs).toContain(`${HOST}/explorer`)
    expect(locs).toContain(`${HOST}/glossary`)
    expect(locs).toContain(`${HOST}/measurement`)
    expect(locs).toContain(`${HOST}/methods`)
    expect(body).not.toContain('/widget')
    expect(body).not.toContain('/_swagger-ui')
  })

  test('names the sitemap in robots.txt', async ({ request }) => {
    const response = await request.get('/robots.txt')
    expect(response.status()).toBe(200)
    expect(response.headers()['content-type']).toContain('text/plain')
    expect(await response.text()).toContain(`Sitemap: ${HOST}/sitemap.xml`)
  })

  for (const path of ['/sitemap_index.xml', '/ads.txt', '/nothing.xml']) {
    test(`answers ${path} with a 404, not a 200 with the page`, async ({ request }) => {
      const response = await request.get(path)
      expect(response.status()).toBe(404)
    })
  }
})

test.describe('the shell', () => {
  test('carries the title, description, canonical link and social tags of the path, without a script', async ({ request }) => {
    const html = await (await request.get('/de/about', { headers: GERMAN })).text()

    expect(html).toContain('<title>Über uns - Wetterdienst</title>')
    expect(html).toMatch(/<meta name="description" content="[^"]+">/)
    expect(html).toContain(`href="${HOST}/de/about"`)
    expect(html).toContain('<meta property="og:title" content="Über uns - Wetterdienst">')
    expect(html).toContain('<meta name="twitter:card" content="summary_large_image">')
    expect(html).toContain(`<meta property="og:image" content="${HOST}/og-image.png">`)
    expect(html).toContain('<meta property="og:image:width" content="1200">')
    expect(html).toContain('<noscript>')
    expect(html).toMatch(/<html\s+lang="de"/)
  })

  test('serves the image of the link preview, as the 1200 x 630 PNG its tags declare', async ({ request }) => {
    const response = await request.get('/og-image.png')
    expect(response.status()).toBe(200)
    expect(response.headers()['content-type']).toContain('image/png')
    const bytes = await response.body()
    // the IHDR chunk: width and height as 32-bit numbers after the 8-byte signature and the chunk's length and name
    expect([bytes.readUInt32BE(16), bytes.readUInt32BE(20)]).toEqual([1200, 630])
  })

  // GH-4777: the server sent the home page's title for the pages out of the index, above the page's own heading, until the script had run
  test('names a page out of the index by its own title, in the language of its URL, without a script', async ({ request }) => {
    for (const [path, title] of [['/settings', 'Settings - Wetterdienst'], ['/de/settings', 'Einstellungen - Wetterdienst'], ['/widget', 'Forecast - Wetterdienst']] as const) {
      const html = await (await request.get(path)).text()
      expect(html, path).toContain(`<title>${title}</title>`)
      expect(html, path).toContain(`<meta property="og:title" content="${title}">`)
      expect(html, path).not.toContain('<title>Wetterdienst – ')
    }
  })

  test('asks for the widget to be left out of the index, by tag and by header', async ({ request }) => {
    const response = await request.get('/widget')
    expect(response.headers()['x-robots-tag']).toBe('noindex')
    expect(await response.text()).toContain('<meta name="robots" content="noindex">')
  })
})

// The documentation and the structured data (GH-4667): every page of the documentation is in the sitemap and says its own canonical link, and the
// structured data the shell carries parses and is under the policy the page is sent with.
test.describe('the documentation and the structured data', () => {
  const GOOGLEBOT = { 'User-Agent': 'Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)' }

  function jsonLd(html: string): any[] {
    return [...html.matchAll(/<script [^>]*type="application\/ld\+json"[^>]*>([\s\S]*?)<\/script>/g)].map(match => JSON.parse(match[1]!))
  }

  test('lists every page of the documentation in the sitemap, once, with no query string', async ({ request }) => {
    const body = await (await request.get('/sitemap.xml')).text()
    const locs = [...body.matchAll(/<loc>([^<]+)<\/loc>/g)].map(match => match[1]!)

    expect(locs).toContain(`${HOST}/docs`)
    expect(locs).toContain(`${HOST}/docs/usage/python-api`)
    const docs = locs.filter(loc => loc.startsWith(`${HOST}/docs`))
    expect(docs.length).toBeGreaterThan(200)
    // the pages the documentation lists in llms.txt, one for each, are the pages of the sitemap: the Web app's among them (GH-4672), and the old one of the web app is not
    const listed = [...(await (await request.get('/llms.txt')).text()).split('\n## Source')[0]!.matchAll(/^- \[[^\]]+\]\(https?:\/\/[^/]+(\/docs[^)]*?)(?:\.md)?\)/gm)].map(match => match[1]!)
    expect(docs.map(loc => loc.slice(HOST.length)).toSorted()).toEqual([...new Set(listed)].toSorted())
    for (const page of ['web-app', 'web-app/forecast', 'web-app/heavy-rainfall', 'web-app/run-your-own'])
      expect(locs).toContain(`${HOST}/docs/${page}`)
    expect(locs).not.toContain(`${HOST}/docs/usage/app`)
    expect(new Set(locs).size).toBe(locs.length)
    expect(locs.filter(loc => loc.includes('?') || loc.endsWith('.html') || loc.endsWith('.md'))).toEqual([])
  })

  test('gives a page of the documentation its own title, description, canonical link and og:url, with no query', async ({ request }) => {
    const html = await (await request.get('/docs/usage/python-api?utm_source=x#section', { headers: GOOGLEBOT })).text()

    expect(html).toContain('<title>Python API - Wetterdienst</title>')
    expect(html).toContain(`rel="canonical" href="${HOST}/docs/usage/python-api">`)
    expect(html).toContain(`<meta property="og:url" content="${HOST}/docs/usage/python-api">`)
    expect(html).toMatch(/<meta name="description" content="[^"]+">/)
  })

  test('tells a path of the documentation that is no page as the site, with no canonical link', async ({ request }) => {
    const html = await (await request.get('/docs/no-such-page', { headers: GOOGLEBOT })).text()

    expect(html).not.toContain('rel="canonical"')
  })

  test('carries WebSite, SoftwareApplication and Organization on the home page, with the nonce of the policy', async ({ request }) => {
    const response = await request.get('/', { headers: GOOGLEBOT })
    const html = await response.text()
    const [graph] = jsonLd(html)

    expect(graph['@context']).toBe('https://schema.org')
    const nodes = Object.fromEntries(graph['@graph'].map((node: any) => [node['@type'], node]))
    expect(Object.keys(nodes).sort()).toEqual(['Organization', 'SoftwareApplication', 'WebSite'])
    expect(nodes.WebSite.url).toBe(`${HOST}/`)
    expect(nodes.SoftwareApplication.operatingSystem).toBe('Web')
    expect(nodes.SoftwareApplication.offers.price).toBe('0')
    expect(nodes.SoftwareApplication.sameAs).toEqual(['https://github.com/earthobservations/wetterdienst', 'https://pypi.org/project/wetterdienst/'])
    expect(nodes.Organization.sameAs).toEqual(['https://www.linkedin.com/company/75559454/'])
    // the policy is not loosened for it: the nonce it names is the one on the script, and `'unsafe-inline'` is not in `script-src`
    const nonce = response.headers()['content-security-policy']!.match(/'nonce-([^']+)'/)?.[1]
    expect(html).toContain(`<script nonce="${nonce}" type="application/ld+json" data-path="/">`)
    expect(response.headers()['content-security-policy']).not.toMatch(/script-src[^;]*'unsafe-inline'/)
  })

  test('carries a BreadcrumbList on a page of the documentation, from the home page to the page', async ({ request }) => {
    const [graph] = jsonLd(await (await request.get('/docs/usage/python-api', { headers: GOOGLEBOT })).text())
    const [list] = graph['@graph']

    expect(list['@type']).toBe('BreadcrumbList')
    expect(list.itemListElement.map((item: any) => item.position)).toEqual(list.itemListElement.map((_: unknown, index: number) => index + 1))
    expect(list.itemListElement[0]).toMatchObject({ name: 'Home', item: `${HOST}/` })
    expect(list.itemListElement[1]).toMatchObject({ name: 'Documentation', item: `${HOST}/docs` })
    expect(list.itemListElement.at(-1)).toMatchObject({ name: 'Python API', item: `${HOST}/docs/usage/python-api` })
  })

  test('shows no violation of the policy for the structured data in a browser, and the page keeps its canonical link', async ({ page, baseURL }) => {
    await mockBackend(page, baseURL!)
    const violations: string[] = []
    await page.addInitScript(() => {
      document.addEventListener('securitypolicyviolation', (event) => {
        ;(window as unknown as { __violations: string[] }).__violations = [...((window as unknown as { __violations?: string[] }).__violations ?? []), event.violatedDirective]
      })
    })
    await page.goto('/')
    await page.waitForLoadState('networkidle')
    violations.push(...await page.evaluate(() => (window as unknown as { __violations?: string[] }).__violations ?? []))

    expect(violations).toEqual([])
    expect(await page.locator('script[type="application/ld+json"]').count()).toBe(1)
    // and the page has taken over from the shell with its one canonical link
    await expect(page.locator('link[rel="canonical"]')).toHaveCount(1)
    await expect(page.locator('link[rel="canonical"]')).toHaveAttribute('href', `${HOST}/`)
  })

  test('is taken over by the page of the documentation with one canonical link and og:url, and the title the server sent', async ({ page, context, baseURL }) => {
    await mockBackend(page, baseURL!)
    await context.addCookies([{ name: 'wd_lang_pick', value: 'en', url: baseURL! }])
    const html = await (await page.request.get('/docs/usage/python-api', { headers: { cookie: 'wd_lang_pick=en' } })).text()
    const sent = /<title>([^<]*)<\/title>/.exec(html)![1]!

    await page.goto('/docs/usage/python-api?utm_source=x')
    await page.waitForLoadState('networkidle')
    await expect(page.getByRole('heading', { level: 1, name: 'Python API' })).toBeVisible()

    expect(sent).toBe('Python API - Wetterdienst')
    await expect(page).toHaveTitle(sent)
    await expect(page.locator('link[rel="canonical"]')).toHaveCount(1)
    await expect(page.locator('link[rel="canonical"]')).toHaveAttribute('href', `${HOST}/docs/usage/python-api`)
    await expect(page.locator('meta[property="og:url"]')).toHaveCount(1)
    await expect(page.locator('meta[property="og:url"]')).toHaveAttribute('content', `${HOST}/docs/usage/python-api`)
    await expect(page.locator('meta[name="description"]')).toHaveCount(1)
    // the structured data is the shell's, for this path
    await expect(page.locator('script[type="application/ld+json"]')).toHaveCount(1)
    await expect(page.locator('script[type="application/ld+json"]')).toHaveAttribute('data-path', '/docs/usage/python-api')
  })

  test('leaves one canonical link, one og:url and no structured data of the page before after a move from the home page to a page of the documentation', async ({ page, context, baseURL }) => {
    await mockBackend(page, baseURL!)
    await context.addCookies([{ name: 'wd_lang_pick', value: 'en', url: baseURL! }])

    await page.goto('/')
    await page.waitForLoadState('networkidle')
    await expect(page.locator('script[type="application/ld+json"]')).toHaveCount(1)

    await page.locator('a[href="/docs"]:visible').first().click()
    await page.waitForURL('**/docs')
    await expect(page.getByRole('heading', { level: 1, name: 'Wetterdienst' })).toBeVisible()

    await expect(page).toHaveTitle('Documentation - Wetterdienst')
    await expect(page.locator('link[rel="canonical"]')).toHaveCount(1)
    await expect(page.locator('link[rel="canonical"]')).toHaveAttribute('href', `${HOST}/docs`)
    await expect(page.locator('meta[property="og:url"]')).toHaveCount(1)
    await expect(page.locator('meta[property="og:url"]')).toHaveAttribute('content', `${HOST}/docs`)
    // the home page's graph does not stay on a page it does not describe
    await expect(page.locator('script[type="application/ld+json"]')).toHaveCount(0)
  })
})

/** The tags that the server writes and the page sets, one list so that none can be forgotten */
const TAGS = [
  'meta[name="description"]',
  'link[rel="canonical"]',
  'meta[property="og:type"]',
  'meta[property="og:site_name"]',
  'meta[property="og:title"]',
  'meta[property="og:description"]',
  'meta[property="og:url"]',
  'meta[property="og:locale"]',
  'meta[property="og:image"]',
  'meta[property="og:image:type"]',
  'meta[property="og:image:width"]',
  'meta[property="og:image:height"]',
  'meta[property="og:image:alt"]',
  'meta[name="twitter:card"]',
  'meta[name="twitter:title"]',
  'meta[name="twitter:description"]',
  'meta[name="twitter:image"]',
  'meta[name="twitter:image:alt"]',
]

test.describe('the page taking the tags over', () => {
  async function counts(page: import('@playwright/test').Page, selectors: string[]) {
    return page.evaluate(list => list.map(selector => document.head.querySelectorAll(selector).length), selectors)
  }

  test('has each tag once after a direct load and after a client-side navigation', async ({ page, context, baseURL }) => {
    await mockBackend(page, baseURL!)
    await context.addCookies([{ name: 'wd_lang_pick', value: 'en', url: baseURL! }])

    await page.goto('/about')
    await page.waitForLoadState('networkidle')
    expect(await counts(page, TAGS)).toEqual(TAGS.map(() => 1))
    await expect(page).toHaveTitle('About - Wetterdienst')
    await expect(page.locator('link[rel="canonical"]')).toHaveAttribute('href', `${HOST}/about`)

    await page.locator('a[href="/glossary"]:visible').first().click()
    await page.waitForURL('**/glossary')
    await expect(page).toHaveTitle('Glossary - Wetterdienst')
    await expect(page.locator('link[rel="canonical"]')).toHaveAttribute('href', `${HOST}/glossary`)
    expect(await counts(page, TAGS)).toEqual(TAGS.map(() => 1))
    expect(await counts(page, ['title'])).toEqual([1])
    // nothing else of the server's is left beside them: the same number of tags of each family as of the list
    expect(await counts(page, ['meta[property^="og:"]', 'meta[name^="twitter:"]'])).toEqual([
      TAGS.filter(tag => tag.includes('og:')).length,
      TAGS.filter(tag => tag.includes('twitter:')).length,
    ])
    // and they say what the page they are on says, not what the page before did
    await expect(page.locator('meta[property="og:title"]')).toHaveAttribute('content', 'Glossary - Wetterdienst')
    await expect(page.locator('meta[name="twitter:title"]')).toHaveAttribute('content', 'Glossary - Wetterdienst')
    await expect(page.locator('meta[property="og:url"]')).toHaveAttribute('content', `${HOST}/glossary`)
  })

  test('drops the noindex of the shell when the visitor leaves a page that had it', async ({ page, context, baseURL }) => {
    await mockBackend(page, baseURL!)
    await context.addCookies([{ name: 'wd_lang_pick', value: 'en', url: baseURL! }])

    await page.goto('/settings')
    await page.waitForLoadState('networkidle')
    expect(await counts(page, ['meta[name="robots"]', 'link[rel="canonical"]'])).toEqual([1, 0])

    await page.locator('a[href="/about"]').first().click()
    await page.waitForURL('**/about')
    await expect(page.locator('link[rel="canonical"]')).toHaveAttribute('href', `${HOST}/about`)
    expect(await counts(page, ['meta[name="robots"]'])).toEqual([0])
  })
})

// The page of each provider of the backend (GH-4119): the server reads the list from the backend (the one this suite
// runs against) for the shell and the sitemap, so the pages are those of `GET /api/providers`, whichever they are.
test.describe('the pages of the providers', () => {
  const escape = (text: string) => text.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;')
  const pattern = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

  test('has a title, a description, a canonical link and a sitemap entry of its own for every provider', async ({ request }) => {
    const { providers } = await (await request.get('/api/providers')).json() as { providers: { provider: string, name_english: string }[] }
    const sitemap = await (await request.get('/sitemap.xml')).text()
    const home = await (await request.get('/de')).text()
    expect(providers.length).toBeGreaterThan(0)

    for (const { provider, name_english: name } of providers) {
      expect(sitemap, provider).toContain(`<loc>${HOST}/providers/${provider}</loc>`)
      expect(sitemap, provider).toContain(`<loc>${HOST}/de/providers/${provider}</loc>`)
      const response = await request.get(`/de/providers/${provider}`)
      expect(response.status(), provider).toBe(200)
      const html = await response.text()
      expect(html, provider).toContain(`<title>${escape(name)} - Wetterdienst</title>`)
      expect(html, provider).toContain(`rel="canonical" href="${HOST}/de/providers/${provider}">`)
      expect(html, provider).toContain(`<meta property="og:url" content="${HOST}/de/providers/${provider}">`)
      expect(html, provider).toContain(`<meta property="og:title" content="${escape(name)} - Wetterdienst">`)
      expect(html, provider).toMatch(new RegExp(`<meta name="description" content="${pattern(escape(name))} \\([^"]+\\) bei Wetterdienst: [^"]+">`))
      // none of them is the home page's head
      expect(html, provider).not.toContain(home.match(/<meta name="description" content="([^"]*)">/)![0])
    }
  })

  test('says its sentence in English where the visitor asks for it', async ({ request }) => {
    const html = await (await request.get('/providers/dwd', { headers: GERMAN })).text()

    expect(html).toMatch(/<meta name="description" content="[^"]+ \([^"]+\) on Wetterdienst: [^"]+, with licence and credit line\./)
    expect(html).toMatch(/<html\s+lang="en"/)
  })

  test('keeps an id the backend does not have out of the sitemap and tells it as the site, as before', async ({ request }) => {
    const sitemap = await (await request.get('/sitemap.xml')).text()
    const response = await request.get('/providers/nowhere-at-all')
    const html = await response.text()

    expect(sitemap).not.toContain('nowhere-at-all')
    // the page of an id the backend does not have is a 404 (GH-4668), told as the site: no canonical link of its own
    expect(response.status()).toBe(404)
    expect(html).not.toContain('rel="canonical"')
    expect(html).toContain('<title>Wetterdienst – ')
  })

  test('is taken over by the page with each tag once, and the title of the provider', async ({ page, context, baseURL }) => {
    await mockBackend(page, baseURL!)
    await context.addCookies([{ name: 'wd_lang_pick', value: 'en', url: baseURL! }])

    await page.goto('/providers/dwd')
    await page.waitForLoadState('networkidle')

    await expect(page).toHaveTitle('German Weather Service - Wetterdienst')
    await expect(page.locator('link[rel="canonical"]')).toHaveAttribute('href', `${HOST}/providers/dwd`)
    await expect(page.locator('meta[property="og:url"]')).toHaveAttribute('content', `${HOST}/providers/dwd`)
    await expect(page.locator('meta[name="description"]')).toHaveAttribute('content', /^German Weather Service \(Germany\) on Wetterdienst: /)
    const selectors = [...TAGS, 'title']
    const counts = await page.evaluate(list => list.map(selector => document.head.querySelectorAll(selector).length), selectors)
    expect(counts).toEqual(selectors.map(() => 1))
  })
})
