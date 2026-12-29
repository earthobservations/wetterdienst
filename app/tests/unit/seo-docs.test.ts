import type { SeoDocsPage } from '../../shared/utils/docs-pages'
import type { SeoProvider } from '../../shared/utils/seo'
import { execFileSync } from 'node:child_process'
import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import process from 'node:process'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { hasPendingEntries, releaseDate } from '../../modules/app-release'
import { buildDocs } from '../../modules/docs/build'
import { datesFromFile, fileDates, latestDay } from '../../modules/docs/dates.mjs'
import { docsPaths } from '../../modules/docs/paths'
import { loadDocsPages, resetDocsPages } from '../../server/utils/seoDocs'
import { applySeoHead, message, seoHead } from '../../server/utils/seoHead'
import { resetProviders } from '../../server/utils/seoProviders'
import { cutAtWord, DOCS_DESCRIPTION_LIMIT, DOCS_PAGES_FILE, docsPagesOf } from '../../shared/utils/docs-pages'
import { escapeJsonForHtml, jsonLdScript } from '../../shared/utils/json-ld'
import { LOCALES, localizedPath } from '../../shared/utils/locales'
import {
  DEFAULT_SITE_URL,
  docsTrail,
  findDocsPage,
  NOT_INDEXED,
  OG_IMAGE,
  ORGANIZATION_SAME_AS,
  providerIds,
  SAME_AS,
  SEO_ROUTES,
  sitemapXml,
} from '../../shared/utils/seo'

// The documentation in the sitemap, with a `lastmod` where a date can be backed, a canonical link of its own for each page, the structured data
// (JSON-LD) of the shell, and the image of the link preview (GH-4667). The fixed pages and the pages of the providers are tests/unit/seo.test.ts
// and tests/unit/seo-providers.test.ts.

const APP = join(__dirname, '..', '..')

const DOCS: SeoDocsPage[] = [
  { route: '/docs', title: 'Documentation', seoTitle: 'Documentation', description: 'Wetterdienst gives unified access.', lastmod: '2026-12-01' },
  { route: '/docs/usage', title: 'Choose your surface', seoTitle: 'Choose your surface', description: 'Pick one.', parent: undefined },
  { route: '/docs/usage/python-api', title: 'Python API', seoTitle: 'Python API', description: 'The Python API of Wetterdienst.', parent: '/docs/usage', lastmod: '2026-11-20' },
  { route: '/docs/data/provider/aemet/observation/hourly', title: 'hourly', seoTitle: 'AEMET / Observation / hourly', description: 'Hourly data.', parent: '/docs/data/provider/aemet/observation' },
  { route: '/docs/data/provider/aemet/observation', title: 'Observation', seoTitle: 'AEMET / Observation', description: 'Observations.', parent: '/docs/data/provider/aemet' },
  { route: '/docs/data/provider/aemet', title: 'AEMET', seoTitle: 'AEMET', description: 'AEMET.', parent: '/docs/data/provider' },
  { route: '/docs/data/provider', title: 'Providers', seoTitle: 'Providers', description: 'The providers.' },
]
const PROVIDERS: SeoProvider[] = [
  { provider: 'dwd', name_english: 'German Weather Service', country: 'Germany', country_code: 'DE', networks: [{ kind: 'observation' }] },
]

const locs = (xml: string) => [...xml.matchAll(/<loc>([^<]+)<\/loc>/g)].map(match => match[1]!)
const entries = (xml: string) => [...xml.matchAll(/<url><loc>([^<]+)<\/loc>(?:<lastmod>([^<]+)<\/lastmod>)?(?:<xhtml:link [^>]*\/>)*<\/url>/g)].map(match => [match[1], match[2]])

/** The paths of the pages of `app/pages`, as the router makes them from the file names; a `[param]` page is left out. */
function pagePaths(directory = join(APP, 'app', 'pages'), prefix = ''): string[] {
  return readdirSync(directory, { withFileTypes: true }).flatMap((entry) => {
    if (entry.isDirectory())
      return pagePaths(join(directory, entry.name), `${prefix}/${entry.name}`)
    const name = entry.name.replace(/\.vue$/, '')
    return name.startsWith('[') ? [] : [name === 'index' ? (prefix || '/') : `${prefix}/${name}`]
  })
}

describe('the pages of the documentation, as the build lists them', () => {
  it('reads the entries of the file and drops what is not one', () => {
    expect(docsPagesOf(DOCS)).toHaveLength(DOCS.length)
    expect(docsPagesOf([...DOCS, null, 'x', { route: '/other', title: 'a', seoTitle: 'a', description: 'a' }, { route: '/docs/x?q=1', title: 'a', seoTitle: 'a', description: 'a' }, { ...DOCS[0], lastmod: 'yesterday' }])).toHaveLength(DOCS.length)
    expect(docsPagesOf({ not: 'a list' })).toEqual([])
    expect(docsPagesOf(undefined)).toEqual([])
  })

  it('cuts a description at the end of a word, with an ellipsis, to the length a result shows', () => {
    const long = 'word '.repeat(100)
    const cut = cutAtWord(long)
    expect(cut.length).toBeLessThanOrEqual(DOCS_DESCRIPTION_LIMIT)
    expect(cut.endsWith('word…')).toBe(true)
    expect(cutAtWord('  a   short\n text ')).toBe('a short text')
    expect(cutAtWord('x'.repeat(500)).length).toBeLessThanOrEqual(DOCS_DESCRIPTION_LIMIT)
  })

  it('finds a page by its route as the build wrote it, and no other path', () => {
    expect(findDocsPage('/docs/usage/python-api', DOCS)?.title).toBe('Python API')
    expect(findDocsPage('/docs/usage/python-api/', DOCS)?.title).toBe('Python API')
    expect(findDocsPage('/docs/usage/python-api?x=1#a', DOCS)?.title).toBe('Python API')
    expect(findDocsPage('/docs', DOCS)?.title).toBe('Documentation')
    // the routes are case-sensitive, and a path that no page has is none
    expect(findDocsPage('/docs/Usage/python-api', DOCS)).toBeUndefined()
    expect(findDocsPage('/docs/usage/python-api.md', DOCS)).toBeUndefined()
    expect(findDocsPage('/about', DOCS)).toBeUndefined()
    expect(findDocsPage('/docsx', DOCS)).toBeUndefined()
  })

  it('walks from the home of the documentation to a page by the pages whose toctrees lead to it', () => {
    const trail = (route: string) => docsTrail(findDocsPage(route, DOCS)!, DOCS).map(page => page.route)
    expect(trail('/docs')).toEqual(['/docs'])
    expect(trail('/docs/usage')).toEqual(['/docs', '/docs/usage'])
    expect(trail('/docs/data/provider/aemet/observation/hourly')).toEqual(['/docs', '/docs/data/provider', '/docs/data/provider/aemet', '/docs/data/provider/aemet/observation', '/docs/data/provider/aemet/observation/hourly'])
  })

  it('is read from the build\'s server asset once, and is none where the asset is not there', async () => {
    const getItem = vi.fn(async () => DOCS)
    vi.stubGlobal('useStorage', () => ({ getItem }))
    resetDocsPages()
    expect((await loadDocsPages()).map(page => page.route)).toEqual(DOCS.map(page => page.route))
    await loadDocsPages()
    expect(getItem).toHaveBeenCalledTimes(1)
    expect(getItem).toHaveBeenCalledWith(DOCS_PAGES_FILE)

    // a driver that hands the text, or the bytes, of the file
    vi.stubGlobal('useStorage', () => ({ getItem: async () => JSON.stringify(DOCS) }))
    resetDocsPages()
    expect(await loadDocsPages()).toHaveLength(DOCS.length)
    vi.stubGlobal('useStorage', () => ({ getItem: async () => new TextEncoder().encode(JSON.stringify(DOCS)) }))
    resetDocsPages()
    expect(await loadDocsPages()).toHaveLength(DOCS.length)

    vi.stubGlobal('useStorage', () => ({ getItem: async () => null }))
    resetDocsPages()
    expect(await loadDocsPages()).toEqual([])

    // a failed read is not kept: the next request reads again
    vi.spyOn(console, 'warn').mockImplementation(() => {})
    const failing = vi.fn().mockRejectedValueOnce(new Error('disk')).mockResolvedValue(DOCS)
    vi.stubGlobal('useStorage', () => ({ getItem: failing }))
    resetDocsPages()
    expect(await loadDocsPages()).toEqual([])
    expect(await loadDocsPages()).toHaveLength(DOCS.length)
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
    resetDocsPages()
  })
})

describe('the sitemap with the documentation', () => {
  it('lists every page of the documentation after the pages of the app and of the providers, each once', () => {
    const urls = locs(sitemapXml(DEFAULT_SITE_URL, providerIds(PROVIDERS), { docs: DOCS }))

    // the pages of the app and of the providers have a URL for each language, the documentation, which is English, one (GH-4669)
    expect(urls).toHaveLength((SEO_ROUTES.length + PROVIDERS.length) * LOCALES.length + DOCS.length)
    expect(urls.slice(-DOCS.length)).toEqual(DOCS.map(page => `${DEFAULT_SITE_URL}${page.route}`))
    expect(urls).toContain(`${DEFAULT_SITE_URL}/docs`)
    expect(new Set(urls).size).toBe(urls.length)
    for (const url of urls)
      expect(url).not.toMatch(/[?#]|\.html$|\.md$|\/$(?<!^https:\/\/wetterdienst\.eobs\.org\/)/)
  })

  it('lists a page once where the list names it twice', () => {
    const urls = locs(sitemapXml(DEFAULT_SITE_URL, ['dwd', 'dwd'], { docs: [...DOCS, DOCS[2]!] }))
    expect(new Set(urls).size).toBe(urls.length)
  })

  it('writes the lastmod of a page of the documentation that has one, and none for one that has none', () => {
    const rows = entries(sitemapXml(DEFAULT_SITE_URL, [], { docs: DOCS }))
    expect(rows.find(([loc]) => loc === `${DEFAULT_SITE_URL}/docs`)).toEqual([`${DEFAULT_SITE_URL}/docs`, '2026-12-01'])
    expect(rows.find(([loc]) => loc === `${DEFAULT_SITE_URL}/docs/usage`)).toEqual([`${DEFAULT_SITE_URL}/docs/usage`, undefined])
    // every `<url>` is read by the pattern, so none has a lastmod that is not in the form `YYYY-MM-DD`
    expect(rows).toHaveLength(SEO_ROUTES.length * LOCALES.length + DOCS.length)
  })

  it('writes the day of the app\'s release for the pages of the app, and for no page of a provider', () => {
    const rows = entries(sitemapXml(DEFAULT_SITE_URL, ['dwd'], { appLastmod: '2026-12-08' }))
    for (const route of SEO_ROUTES) {
      for (const { code } of LOCALES)
        expect(rows.find(([loc]) => loc === `${DEFAULT_SITE_URL}${localizedPath(code, route.path)}`)?.[1], `${code} ${route.path}`).toBe('2026-12-08')
    }
    expect(rows.find(([loc]) => loc === `${DEFAULT_SITE_URL}/providers/dwd`)).toEqual([`${DEFAULT_SITE_URL}/providers/dwd`, undefined])
    expect(rows.find(([loc]) => loc === `${DEFAULT_SITE_URL}/de/providers/dwd`)).toEqual([`${DEFAULT_SITE_URL}/de/providers/dwd`, undefined])
  })

  it('writes no lastmod that is no date', () => {
    expect(sitemapXml(DEFAULT_SITE_URL, [], { appLastmod: 'now' })).not.toContain('lastmod')
    expect(sitemapXml(DEFAULT_SITE_URL, [], { appLastmod: '2026-12-08T10:00:00Z' })).not.toContain('lastmod')
    expect(sitemapXml(DEFAULT_SITE_URL, [], { docs: [{ ...DOCS[0]!, lastmod: '2026-12-08T10:00:00Z' }] })).not.toContain('lastmod')
    expect(sitemapXml(DEFAULT_SITE_URL)).not.toContain('lastmod')
  })
})

describe('the sitemap and the routes of the app', () => {
  // The number of URLs is the number of the routes there are: the pages of `app/pages` that are in the index, the pages of the providers the
  // backend lists, and the pages of the documentation, which the build converts from `docs/`, so no page is left out or listed that is not there.
  it('has as many URLs as there are pages of the app, of the providers and of the documentation, none twice, none with a query string', async () => {
    const root = mkdtempSync(join(tmpdir(), 'docs-sitemap-'))
    const paths = docsPaths()
    try {
      const built = await buildDocs({ root, env: { WD_DOCS_DIR: paths.source, WD_DOCS_GENERATED: paths.generated, WD_DOCS_OUTPUTS: paths.outputs } })
      const file = join(root, '.docs-build', 'llms', DOCS_PAGES_FILE)
      expect(existsSync(file)).toBe(true)
      const docs = docsPagesOf(JSON.parse(readFileSync(file, 'utf8')))
      // every page that was built is listed, and no more
      expect(docs.map(page => page.route)).toEqual(built.pages.map(page => page.route))
      expect(docs.length).toBeGreaterThanOrEqual(198)
      // and the routes are those of the Markdown files the server serves, which the build wrote on its own: `docs.md` is `/docs`
      const served = (directory: string, prefix: string): string[] => readdirSync(directory, { withFileTypes: true }).flatMap(entry =>
        entry.isDirectory() ? served(join(directory, entry.name), `${prefix}/${entry.name}`) : entry.name.endsWith('.md') ? [`${prefix}/${entry.name.replace(/\.md$/, '')}`.replace(/\/index$/, '') || '/docs'] : [])
      const markdown = ['/docs', ...served(join(root, '.docs-build', 'public', 'docs'), '/docs')].filter(route => route !== '/docs/')
      expect([...new Set(markdown)].sort()).toEqual(docs.map(page => page.route).sort())

      const appPages = pagePaths().filter(path => !Object.hasOwn(NOT_INDEXED, path))
      expect(appPages.length).toBe(SEO_ROUTES.length)
      const urls = locs(sitemapXml(DEFAULT_SITE_URL, providerIds(PROVIDERS), { docs, appLastmod: '2026-12-08' }))

      // the pages of the app and the providers' have a URL for each language, the documentation's pages (English) one (GH-4669)
      expect(urls).toHaveLength((appPages.length + PROVIDERS.length) * LOCALES.length + docs.length)
      expect(new Set(urls).size).toBe(urls.length)
      expect(urls.filter(url => url.includes('?') || url.includes('#'))).toEqual([])
      // the page of every route is in it, in every language
      for (const path of appPages) {
        for (const { code } of LOCALES)
          expect(urls, `${code} ${path}`).toContain(`${DEFAULT_SITE_URL}${localizedPath(code, path)}`)
      }
      for (const page of docs)
        expect(urls, page.route).toContain(`${DEFAULT_SITE_URL}${page.route}`)
    }
    finally {
      rmSync(root, { recursive: true, force: true })
    }
  }, 60_000)
})

describe('the title, description and canonical link of a page of the documentation', () => {
  const tag = (tags: string, pattern: RegExp) => pattern.exec(tags)?.[1]

  it('are the page\'s own, with the canonical link and og:url of the page\'s path and no query', () => {
    const head = seoHead('/docs/usage/python-api?utm=x#top', 'en', DEFAULT_SITE_URL, [], DOCS)

    expect(head.title).toBe('Python API - Wetterdienst')
    expect(tag(head.tags, /<meta name="description" content="([^"]*)">/)).toBe('The Python API of Wetterdienst.')
    expect(tag(head.tags, /<link rel="canonical" href="([^"]*)">/)).toBe('https://wetterdienst.eobs.org/docs/usage/python-api')
    expect(tag(head.tags, /<meta property="og:url" content="([^"]*)">/)).toBe('https://wetterdienst.eobs.org/docs/usage/python-api')
    expect(tag(head.tags, /<meta property="og:title" content="([^"]*)">/)).toBe('Python API - Wetterdienst')
    expect(tag(head.tags, /<meta name="twitter:title" content="([^"]*)">/)).toBe('Python API - Wetterdienst')
    expect(head.noindex).toBe(false)
    expect(head.tags).not.toContain('noindex')
  })

  it('tell the pages of one title apart by the title the build made for the document', () => {
    expect(seoHead('/docs/data/provider/aemet/observation/hourly', 'en', DEFAULT_SITE_URL, [], DOCS).title).toBe('AEMET / Observation / hourly - Wetterdienst')
    expect(seoHead('/docs', 'en', DEFAULT_SITE_URL, [], DOCS).title).toBe('Documentation - Wetterdienst')
  })

  it('give a path that is no page of the documentation the head of the site, with no canonical link', () => {
    for (const path of ['/docs/no-such-page', '/docs/Usage', '/docs/usage/python-api.md']) {
      const head = seoHead(path, 'en', DEFAULT_SITE_URL, [], DOCS)
      expect(head.tags, path).not.toContain('rel="canonical"')
      expect(head.jsonLd, path).toBe('')
    }
    // and where the build has no list at all
    expect(seoHead('/docs/usage/python-api', 'en', DEFAULT_SITE_URL).tags).not.toContain('rel="canonical"')
  })

  it('escape what the build wrote: a title and a description are text', () => {
    const page: SeoDocsPage = { route: '/docs/x', title: 'a "b" <c>', seoTitle: 'a "b" <c>', description: '<script>alert(1)</script> & "q"' }
    const sections = { head: [] as string[], bodyPrepend: [] as string[], htmlAttrs: [] as string[] }
    applySeoHead(sections, seoHead('/docs/x', 'en', DEFAULT_SITE_URL, [], [page]))
    const written = sections.head.join('')

    expect(written).toContain('<title>a &quot;b&quot; &lt;c&gt; - Wetterdienst</title>')
    expect(written).toContain('content="&lt;script&gt;alert(1)&lt;/script&gt; &amp; &quot;q&quot;"')
    expect(written.match(/<script/g)).toHaveLength(1)
  })
})

describe('the structured data of the shell', () => {
  const graphOf = (html: string) => {
    const match = /<script type="application\/ld\+json" data-path="[^"]*">([\s\S]*?)<\/script>/.exec(html)
    return match ? JSON.parse(match[1]!) : undefined
  }

  it('is JSON that parses back to what was written, whatever the text holds', () => {
    const hostile = '</script><script>alert(1)</script><!-- & \u2028 \u2029 "quoted" \\ '
    const script = jsonLdScript({ name: hostile }, '/a"b&c')
    const open = '<script type="application/ld+json" data-path="/a&quot;b&amp;c">'

    // the path it describes is an attribute, escaped as one
    expect(script.startsWith(open)).toBe(true)
    expect(script.endsWith('</script>')).toBe(true)
    const body = script.slice(open.length, -'</script>'.length)
    // no way out of the element or into a comment, and no character JavaScript takes for a line end
    expect(body).not.toMatch(/[<>&\u2028\u2029]/)
    expect(body).not.toContain('</script')
    expect(body).not.toContain('<!--')
    expect(JSON.parse(body)).toEqual({ name: hostile })
    expect(escapeJsonForHtml('{"a":"</script>"}')).toBe('{"a":"\\u003c/script\\u003e"}')
  })

  it('tells the home page as WebSite, SoftwareApplication and Organization, in the language of the page', () => {
    const graph = graphOf(seoHead('/', 'de', DEFAULT_SITE_URL).jsonLd)

    expect(graph['@context']).toBe('https://schema.org')
    const byType = Object.fromEntries(graph['@graph'].map((node: any) => [node['@type'], node]))
    expect(Object.keys(byType).sort()).toEqual(['Organization', 'SoftwareApplication', 'WebSite'])
    // the page's own address, in the language of the page (GH-4669)
    expect(byType.WebSite).toMatchObject({ name: 'Wetterdienst', url: 'https://wetterdienst.eobs.org/de', inLanguage: 'de' })
    expect(byType.SoftwareApplication).toMatchObject({
      name: 'Wetterdienst',
      url: 'https://wetterdienst.eobs.org/de',
      operatingSystem: 'Web',
      applicationCategory: 'ReferenceApplication',
      offers: { '@type': 'Offer', 'price': '0', 'priceCurrency': 'EUR' },
      license: 'https://github.com/earthobservations/wetterdienst/blob/main/LICENSE.md',
    })
    expect(byType.SoftwareApplication.sameAs).toEqual([...SAME_AS])
    expect(SAME_AS).toEqual(['https://github.com/earthobservations/wetterdienst', 'https://pypi.org/project/wetterdienst/'])
    expect(byType.Organization.sameAs).toEqual([...ORGANIZATION_SAME_AS])
    expect(ORGANIZATION_SAME_AS).toEqual(['https://www.linkedin.com/company/75559454/'])
    // the organization is the one the software's licence names, and the software names it as its author
    expect(byType.Organization).toMatchObject({ name: 'earthobservations', url: 'https://github.com/earthobservations' })
    expect(byType.SoftwareApplication.author).toEqual({ '@id': byType.Organization['@id'] })
    expect(graphOf(seoHead('/', 'en', 'https://weather.example.org').jsonLd)['@graph'][0].url).toBe('https://weather.example.org/')
  })

  it('tells a page of the app as a trail from the home page to it, with every step its canonical address', () => {
    const graph = graphOf(seoHead('/privacy', 'en', DEFAULT_SITE_URL).jsonLd)

    expect(graph['@graph']).toEqual([{
      '@type': 'BreadcrumbList',
      'itemListElement': [
        { '@type': 'ListItem', 'position': 1, 'name': 'Home', 'item': 'https://wetterdienst.eobs.org/' },
        { '@type': 'ListItem', 'position': 2, 'name': 'Privacy', 'item': 'https://wetterdienst.eobs.org/datenschutz' },
      ],
    }])
  })

  it('tells a page of a provider as Home, Providers, the provider, and the page of the documentation by the pages above it', () => {
    const provider = graphOf(seoHead('/providers/dwd', 'en', DEFAULT_SITE_URL, PROVIDERS).jsonLd)['@graph'][0].itemListElement
    expect(provider.map((item: any) => [item.name, item.item])).toEqual([
      ['Home', 'https://wetterdienst.eobs.org/'],
      ['Providers', 'https://wetterdienst.eobs.org/providers'],
      ['German Weather Service', 'https://wetterdienst.eobs.org/providers/dwd'],
    ])

    const docs = graphOf(seoHead('/docs/data/provider/aemet/observation/hourly', 'en', DEFAULT_SITE_URL, [], DOCS).jsonLd)['@graph'][0].itemListElement
    expect(docs.map((item: any) => item.name)).toEqual(['Home', 'Documentation', 'Providers', 'AEMET', 'Observation', 'hourly'])
    expect(docs.map((item: any) => item.position)).toEqual([1, 2, 3, 4, 5, 6])
    expect(docs.at(-1).item).toBe('https://wetterdienst.eobs.org/docs/data/provider/aemet/observation/hourly')
    expect(graphOf(seoHead('/docs', 'en', DEFAULT_SITE_URL, [], DOCS).jsonLd)['@graph'][0].itemListElement.map((item: any) => item.name)).toEqual(['Home', 'Documentation'])
  })

  it('has none for a page that is left out of the index, and none for a path that is no page', () => {
    for (const path of ['/widget', '/settings', '/nothing-here', '/providers/dwd'])
      expect(seoHead(path, 'en', DEFAULT_SITE_URL).jsonLd, path).toBe('')
  })

  it('cannot be broken out of by the name of a provider or of a page of the documentation', () => {
    const provider = { ...PROVIDERS[0]!, name_english: '</script><img src=x onerror=alert(1)>' }
    const page: SeoDocsPage = { ...DOCS[2]!, title: '<!-- x -->\u2028' }
    for (const head of [seoHead('/providers/dwd', 'en', DEFAULT_SITE_URL, [provider]), seoHead('/docs/usage/python-api', 'en', DEFAULT_SITE_URL, [], [DOCS[0]!, page])]) {
      expect(head.jsonLd.match(/<\/script>/g)).toHaveLength(1)
      expect(head.jsonLd.match(/<script/g)).toHaveLength(1)
      expect(head.jsonLd).not.toContain('<!--')
      expect(graphOf(head.jsonLd)).toBeDefined()
    }
  })

  it('goes into the head as an element of its own, after the tags, and is left out where there is none', () => {
    const sections = { head: ['<title>x</title>'], bodyPrepend: [] as string[], htmlAttrs: [] as string[] }
    applySeoHead(sections, seoHead('/', 'en', DEFAULT_SITE_URL))
    // (the script that takes a visitor who picked a language to it is the first element, `tests/unit/language-move.test.ts`)
    expect(sections.head).toHaveLength(4)
    expect(sections.head[3]!.startsWith('<script type="application/ld+json" data-path="/">')).toBe(true)
    // the tags hold no script: nuxt-security reads each element of the head for the tags it puts the nonce on
    expect(sections.head[2]).not.toContain('<script')

    const none = { head: ['<title>x</title>'], bodyPrepend: [] as string[], htmlAttrs: [] as string[] }
    applySeoHead(none, seoHead('/widget', 'en', DEFAULT_SITE_URL))
    expect(none.head).toHaveLength(2)
  })

  it('stays under the policy the page is sent with: that has no `unsafe-inline` for scripts, and the data block needs none', async () => {
    // a `<script>` that is no JavaScript is a data block the browser never runs, which a `script-src` does not govern, so the policy was not
    // touched for it: the test holds that nobody loosens it instead (the nonce on the element is nuxt-security's, tests/e2e/seo.spec.ts)
    vi.stubGlobal('defineNuxtConfig', (config: any) => config)
    vi.doMock('@tailwindcss/vite', () => ({ default: () => ({ name: 'tailwindcss-stub' }) }))
    const config = (await import('../../nuxt.config')).default as any
    const scriptSrc: string[] = config.security.headers.contentSecurityPolicy['script-src']
    expect(scriptSrc).not.toContain('\'unsafe-inline\'')
    expect(scriptSrc).not.toContain('\'unsafe-eval\'')
    expect(scriptSrc).toContain('\'nonce-{{nonce}}\'')
    vi.unstubAllGlobals()
    vi.doUnmock('@tailwindcss/vite')
    vi.resetModules()
  })
})

describe('the image of the link preview', () => {
  it('is named by the og and twitter tags, with its size and an alternative text in every language, as a large card', () => {
    const head = seoHead('/glossary', 'fr', DEFAULT_SITE_URL)
    expect(OG_IMAGE).toEqual({ path: '/og-image.png', width: 1200, height: 630 })
    expect(head.tags).toContain('<meta property="og:image" content="https://wetterdienst.eobs.org/og-image.png">')
    expect(head.tags).toContain('<meta property="og:image:type" content="image/png">')
    expect(head.tags).toContain('<meta property="og:image:width" content="1200">')
    expect(head.tags).toContain('<meta property="og:image:height" content="630">')
    expect(head.tags).toContain(`<meta property="og:image:alt" content="${message('fr', 'seo.imageAlt')}">`)
    expect(message('fr', 'seo.imageAlt')).toContain('le logo de l\'application')
    expect(head.tags).toContain('<meta name="twitter:card" content="summary_large_image">')
    expect(head.tags).toContain('<meta name="twitter:image" content="https://wetterdienst.eobs.org/og-image.png">')
    expect(head.tags).toContain(`<meta name="twitter:image:alt" content="${message('fr', 'seo.imageAlt')}">`)
    expect(head.tags).not.toContain('apple-touch-icon')
  })

  it('is the same on every page, the pages of the documentation and of the providers included', () => {
    for (const head of [seoHead('/', 'en', DEFAULT_SITE_URL), seoHead('/providers/dwd', 'en', DEFAULT_SITE_URL, PROVIDERS), seoHead('/docs/usage', 'en', DEFAULT_SITE_URL, [], DOCS)])
      expect(head.tags).toContain('<meta property="og:image" content="https://wetterdienst.eobs.org/og-image.png">')
  })
})

describe('the plugin and the sitemap route with the documentation', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
    vi.resetModules()
    resetDocsPages()
    resetProviders()
  })

  function stubStorage() {
    vi.stubGlobal('useStorage', () => ({ getItem: async () => DOCS }))
    resetDocsPages()
  }

  it('writes the head of a page of the documentation into the shell, from the list the build wrote', async () => {
    stubStorage()
    let hook: ((html: any, context: { event: any }) => unknown) | undefined
    vi.stubGlobal('defineNitroPlugin', (plugin: (app: any) => void) => plugin({ hooks: { hook: (name: string, fn: typeof hook) => name === 'render:html' && (hook = fn) } }))
    vi.stubGlobal('getCookie', () => 'en')
    vi.stubGlobal('getRequestHeader', () => undefined)
    vi.stubGlobal('useRuntimeConfig', () => ({ public: { siteUrl: DEFAULT_SITE_URL } }))
    vi.stubGlobal('appendResponseHeader', () => {})
    vi.stubGlobal('setResponseHeader', () => {})
    vi.resetModules()
    await import('../../server/plugins/seo-head')
    const html = { head: ['<title>Wetterdienst</title>'], bodyPrepend: [] as string[], htmlAttrs: [] as string[] }
    await hook!(html, { event: { path: '/docs/usage/python-api?utm_source=x' } })

    const head = html.head.join('')
    expect(head).toContain('<title>Python API - Wetterdienst</title>')
    expect(head).toContain('<link rel="canonical" href="https://wetterdienst.eobs.org/docs/usage/python-api">')
    expect(head).toContain('"@type":"BreadcrumbList"')
  })

  it('serves the sitemap with the pages of the documentation and the lastmod of what can be backed', async () => {
    stubStorage()
    vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new TypeError('fetch failed'))))
    vi.spyOn(console, 'warn').mockImplementation(() => {})
    vi.stubGlobal('defineEventHandler', (handler: unknown) => handler)
    vi.stubGlobal('useRuntimeConfig', () => ({ appLastmod: '2026-12-08', public: { siteUrl: 'https://weather.example.org' } }))
    vi.stubGlobal('setResponseHeader', () => {})
    const { default: handler } = await import('../../server/routes/sitemap.xml')
    const body = String(await (handler as (event: unknown) => unknown)({}))

    expect(body).toBe(sitemapXml('https://weather.example.org', [], { docs: DOCS, appLastmod: '2026-12-08' }))
    expect(body).toContain('<loc>https://weather.example.org/docs/usage/python-api</loc><lastmod>2026-11-20</lastmod>')
    expect(body).toContain('<loc>https://weather.example.org/about</loc><lastmod>2026-12-08</lastmod>')
  })
})

describe('the day a page was last changed, from git', () => {
  const directories: string[] = []
  afterEach(() => {
    for (const directory of directories.splice(0))
      rmSync(directory, { recursive: true, force: true })
  })

  /** A repository of its own, in a folder of its own, whose commits have the dates they are given */
  function repository(): { root: string, git: (...args: string[]) => string, commit: (date: string, message: string) => void } {
    const root = mkdtempSync(join(tmpdir(), 'docs-dates-'))
    directories.push(root)
    const env = { ...process.env, GIT_CONFIG_GLOBAL: '/dev/null', GIT_CONFIG_SYSTEM: '/dev/null', GIT_AUTHOR_NAME: 't', GIT_AUTHOR_EMAIL: 't@example.org', GIT_COMMITTER_NAME: 't', GIT_COMMITTER_EMAIL: 't@example.org' }
    const git = (...args: string[]) => execFileSync('git', ['-C', root, '-c', 'commit.gpgsign=false', ...args], { encoding: 'utf8', env })
    git('init', '-q', '-b', 'main')
    const commit = (date: string, message: string) => {
      git('add', '-A')
      execFileSync('git', ['-C', root, '-c', 'commit.gpgsign=false', 'commit', '-q', '-m', message], { env: { ...env, GIT_AUTHOR_DATE: date, GIT_COMMITTER_DATE: date } })
    }
    return { root, git, commit }
  }

  it('dates a file by the last commit that changed it, in UTC, and a file that was not changed since by the one before', () => {
    const { root, commit } = repository()
    mkdirSync(join(root, 'docs', 'usage'), { recursive: true })
    writeFileSync(join(root, 'docs', 'a.md'), '# A\n')
    writeFileSync(join(root, 'docs', 'usage', 'b.md'), '# B\n')
    writeFileSync(join(root, 'README.md'), '# R\n')
    commit('2026-01-10T12:00:00+00:00', 'first')
    writeFileSync(join(root, 'docs', 'a.md'), '# A2\n')
    // 23:30 at UTC-2 is 01:30 the next day in UTC: the day is the one in UTC
    commit('2026-03-05T23:30:00-02:00', 'second')

    const dates = fileDates(join(root, 'docs'), [join(root, 'docs'), join(root, 'README.md')])!
    expect(dates.of(join(root, 'docs', 'a.md'))).toBe('2026-03-06')
    expect(dates.of(join(root, 'docs', 'usage', 'b.md'))).toBe('2026-01-10')
    expect(dates.of(join(root, 'README.md'))).toBe('2026-01-10')
    // a file that was never committed has no date
    expect(dates.of(join(root, 'docs', 'nope.md'))).toBeUndefined()
  })

  it('gives no date to a file that has changes git has not committed, or was never committed', () => {
    const { root, commit } = repository()
    mkdirSync(join(root, 'docs'), { recursive: true })
    writeFileSync(join(root, 'docs', 'a.md'), '# A\n')
    writeFileSync(join(root, 'docs', 'b.md'), '# B\n')
    commit('2026-01-10T12:00:00+00:00', 'first')
    writeFileSync(join(root, 'docs', 'a.md'), '# A edited\n')
    writeFileSync(join(root, 'docs', 'new.md'), '# New\n')

    const dates = fileDates(join(root, 'docs'), [join(root, 'docs')])!
    expect(dates.of(join(root, 'docs', 'a.md'))).toBeUndefined()
    expect(dates.of(join(root, 'docs', 'new.md'))).toBeUndefined()
    expect(dates.of(join(root, 'docs', 'b.md'))).toBe('2026-01-10')
  })

  it('gives no date at all from a shallow clone, whose every file would carry the one commit it holds', () => {
    const { root, commit } = repository()
    mkdirSync(join(root, 'docs'), { recursive: true })
    writeFileSync(join(root, 'docs', 'a.md'), '# A\n')
    commit('2026-01-10T12:00:00+00:00', 'first')
    writeFileSync(join(root, 'docs', 'b.md'), '# B\n')
    commit('2026-02-10T12:00:00+00:00', 'second')

    const clone = mkdtempSync(join(tmpdir(), 'docs-dates-clone-'))
    directories.push(clone)
    execFileSync('git', ['clone', '-q', '--depth', '1', `file://${root}`, join(clone, 'c')], { env: { ...process.env, GIT_CONFIG_GLOBAL: '/dev/null' } })

    expect(fileDates(join(clone, 'c', 'docs'), [join(clone, 'c', 'docs')])).toBeUndefined()
    // the same files in the full repository are dated
    expect(fileDates(join(root, 'docs'), [join(root, 'docs')])?.of(join(root, 'docs', 'a.md'))).toBe('2026-01-10')
  })

  it('gives none where there is no repository, or the files are outside it', () => {
    const outside = mkdtempSync(join(tmpdir(), 'docs-dates-none-'))
    directories.push(outside)
    expect(fileDates(outside, [outside])).toBeUndefined()
    const { root, commit } = repository()
    writeFileSync(join(root, 'a.md'), 'a\n')
    commit('2026-01-10T12:00:00+00:00', 'first')
    expect(fileDates(root, [outside])).toBeUndefined()
  })

  it('takes the latest day of a page and what it includes, and none if one of them has none', () => {
    expect(latestDay(['2026-01-10', '2026-03-05', '2026-02-01'])).toBe('2026-03-05')
    expect(latestDay(['2026-01-10', undefined])).toBeUndefined()
    expect(latestDay([])).toBeUndefined()
  })
})

describe('the lastmod of the pages the build lists', () => {
  /** Whether the checkout the tests run in has the whole history, which the dates are read from: a shallow clone (the default of a CI checkout) has not */
  function hasHistory(): boolean {
    try {
      return execFileSync('git', ['-C', __dirname, 'rev-parse', '--is-shallow-repository'], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }).trim() === 'false'
    }
    catch {
      return false
    }
  }

  it('is a day the git history backs where there is one, and absent where there is not: never a build date', async () => {
    const root = mkdtempSync(join(tmpdir(), 'docs-lastmod-'))
    const paths = docsPaths()
    try {
      // a file of dates that is not there, so that the dates of a checkout at the repository's root are not read in its place
      const built = await buildDocs({ root, env: { WD_DOCS_DIR: paths.source, WD_DOCS_GENERATED: paths.generated, WD_DOCS_OUTPUTS: paths.outputs, WD_DOCS_DATES: join(root, 'none.json') } })
      const docs = docsPagesOf(JSON.parse(readFileSync(join(root, '.docs-build', 'llms', DOCS_PAGES_FILE), 'utf8')))
      const dated = docs.filter(page => page.lastmod)
      for (const page of dated) {
        expect(page.lastmod, page.route).toMatch(/^\d{4}-\d{2}-\d{2}$/)
        expect(page.lastmod! <= new Date().toISOString().slice(0, 10), page.route).toBe(true)
      }
      if (hasHistory()) {
        // most pages are dated (a page whose source has uncommitted changes, or whose text is generated, is not)
        expect(dated.length).toBeGreaterThan(docs.length / 2)
        const quickstart = docs.find(page => page.route === '/docs/usage/quickstart')!
        const expected = execFileSync('git', ['-C', paths.source, 'log', '-1', '--format=%cI', '--', join(paths.source, 'usage', 'quickstart.md')], { encoding: 'utf8' }).trim()
        // (a page edited and not yet committed has none, which is the point)
        if (quickstart.lastmod)
          expect(quickstart.lastmod).toBe(new Date(expected).toISOString().slice(0, 10))
        // a page whose text the code generates (the glossary, the API reference) has none: no commit of its own file dates it
        if (existsSync(paths.generated)) {
          for (const file of ['data/parameters.md', 'library/api.md', 'library/core.md', 'library/machinery.md'])
            expect(built.pages.find(page => page.file === file)?.lastmod, file).toBeUndefined()
        }
      }
      else {
        // a shallow clone dates no page: it would date all of them by the one commit it holds
        expect(dated).toEqual([])
        expect(built.pages.filter(page => page.lastmod)).toEqual([])
      }
    }
    finally {
      rmSync(root, { recursive: true, force: true })
    }
  }, 60_000)
})

describe('the dates of the pages where there is no git, or where git has them too', () => {
  const directories: string[] = []
  afterEach(() => {
    for (const directory of directories.splice(0))
      rmSync(directory, { recursive: true, force: true })
  })

  /** A folder with `docs/index.md`, `README.md` (which the home includes) and the app's folder, and what `buildDocs` makes of it */
  function layout(): string {
    const top = mkdtempSync(join(tmpdir(), 'docs-dates-file-'))
    directories.push(top)
    mkdirSync(join(top, 'docs'), { recursive: true })
    mkdirSync(join(top, 'app'), { recursive: true })
    writeFileSync(join(top, 'docs', 'index.md'), '# Home\n\nThe home of the documentation.\n')
    return top
  }

  async function lastmodOfHome(top: string): Promise<string | undefined> {
    const built = await buildDocs({ root: join(top, 'app'), env: { WD_DOCS_GENERATED: join(top, 'none') } })
    const entries = docsPagesOf(JSON.parse(readFileSync(join(top, 'app', '.docs-build', 'llms', DOCS_PAGES_FILE), 'utf8')))
    expect(entries.map(page => page.route)).toEqual(['/docs'])
    expect(built.pages[0]!.lastmod).toBe(entries[0]!.lastmod)
    return entries[0]!.lastmod
  }

  it('reads the dates a workflow wrote down where there is no git, and dates the page by its source', async () => {
    const top = layout()
    writeFileSync(join(top, '.docs-dates.json'), JSON.stringify({ version: 1, dates: { 'docs/index.md': '2026-02-03' } }))

    expect(await lastmodOfHome(top)).toBe('2026-02-03')
  })

  it('has none where there is no git and no file, or the file is not one of this version, or does not date the page', async () => {
    const top = layout()
    expect(await lastmodOfHome(top)).toBeUndefined()
    writeFileSync(join(top, '.docs-dates.json'), JSON.stringify({ version: 2, dates: { 'docs/index.md': '2026-02-03' } }))
    expect(await lastmodOfHome(top)).toBeUndefined()
    writeFileSync(join(top, '.docs-dates.json'), 'not json')
    expect(await lastmodOfHome(top)).toBeUndefined()
    writeFileSync(join(top, '.docs-dates.json'), JSON.stringify({ version: 1, dates: { 'docs/other.md': '2026-02-03' } }))
    expect(await lastmodOfHome(top)).toBeUndefined()
    writeFileSync(join(top, '.docs-dates.json'), JSON.stringify({ version: 1, dates: { 'docs/index.md': 'yesterday' } }))
    expect(await lastmodOfHome(top)).toBeUndefined()
  })

  it('takes the latest day of the page\'s source and of what it includes', async () => {
    const top = layout()
    writeFileSync(join(top, 'docs', 'index.md'), '# Home\n\nThe home.\n\n```{include} ../README.md\n```\n')
    writeFileSync(join(top, 'README.md'), 'Included text.\n')
    writeFileSync(join(top, '.docs-dates.json'), JSON.stringify({ version: 1, dates: { 'docs/index.md': '2026-02-03', 'README.md': '2026-04-05' } }))
    expect(await lastmodOfHome(top)).toBe('2026-04-05')

    // and none where the included file has no date
    writeFileSync(join(top, '.docs-dates.json'), JSON.stringify({ version: 1, dates: { 'docs/index.md': '2026-02-03' } }))
    expect(await lastmodOfHome(top)).toBeUndefined()
  })

  // the page of a tool includes its intro from `app/i18n/about` (GH-4672), which is no file of `docs/`: the date of the page is the later of the two
  async function lastmodOfTool(top: string): Promise<string | undefined> {
    await buildDocs({ root: join(top, 'app'), env: { WD_DOCS_GENERATED: join(top, 'none') } })
    const entries = docsPagesOf(JSON.parse(readFileSync(join(top, 'app', '.docs-build', 'llms', DOCS_PAGES_FILE), 'utf8')))
    return entries.find(page => page.route === '/docs/web-app/forecast')!.lastmod
  }

  function toolLayout(): string {
    const top = layout()
    mkdirSync(join(top, 'docs', 'web-app'), { recursive: true })
    mkdirSync(join(top, 'app', 'i18n', 'about'), { recursive: true })
    writeFileSync(join(top, 'docs', 'index.md'), '# Home\n\nThe home.\n\n```{toctree}\n:hidden:\n\nweb-app/forecast.md\n```\n')
    writeFileSync(join(top, 'docs', 'web-app', 'forecast.md'), '# Forecast\n\n```{include} ../../app/i18n/about/forecast.en.md\n```\n\n## The page\n\nThe details.\n')
    writeFileSync(join(top, 'app', 'i18n', 'about', 'forecast.en.md'), 'The forecast of a station.\n\n## Example\n\nHere.\n\n## Questions\n\n### Why?\n\nSo.\n')
    return top
  }

  it('dates the page of a tool by its source and its intro, from the file of dates', async () => {
    const top = toolLayout()
    const dates = { 'docs/index.md': '2026-02-03', 'docs/web-app/forecast.md': '2026-02-03' }
    writeFileSync(join(top, '.docs-dates.json'), JSON.stringify({ version: 1, dates: { ...dates, 'app/i18n/about/forecast.en.md': '2026-05-06' } }))
    expect(await lastmodOfTool(top)).toBe('2026-05-06')
    // the intro dated earlier than the page: the page's day; and none where the file has no day for the intro (a page one of whose files has none has none)
    writeFileSync(join(top, '.docs-dates.json'), JSON.stringify({ version: 1, dates: { ...dates, 'app/i18n/about/forecast.en.md': '2026-01-01' } }))
    expect(await lastmodOfTool(top)).toBe('2026-02-03')
    writeFileSync(join(top, '.docs-dates.json'), JSON.stringify({ version: 1, dates }))
    expect(await lastmodOfTool(top)).toBeUndefined()
  })

  it('dates the page of a tool from git by the later of its source and its intro, and by the intro alone where only that changed', async () => {
    const top = toolLayout()
    const env = { ...process.env, GIT_CONFIG_GLOBAL: '/dev/null', GIT_CONFIG_SYSTEM: '/dev/null', GIT_AUTHOR_NAME: 't', GIT_AUTHOR_EMAIL: 't@example.org', GIT_COMMITTER_NAME: 't', GIT_COMMITTER_EMAIL: 't@example.org' }
    const commit = (what: string[], date: string) => {
      execFileSync('git', ['-C', top, 'add', ...what], { env })
      execFileSync('git', ['-C', top, '-c', 'commit.gpgsign=false', 'commit', '-q', '-m', what.join(' ')], { env: { ...env, GIT_AUTHOR_DATE: `${date}T12:00:00+00:00`, GIT_COMMITTER_DATE: `${date}T12:00:00+00:00` } })
    }
    execFileSync('git', ['-C', top, 'init', '-q', '-b', 'main'], { env })
    commit(['docs'], '2026-01-10')
    commit(['app/i18n/about'], '2026-03-04')
    expect(await lastmodOfTool(top)).toBe('2026-03-04')
    // an intro changed and not committed has no day git can back: the page has none
    writeFileSync(join(top, 'app', 'i18n', 'about', 'forecast.en.md'), 'Changed.\n\n## Example\n\nHere.\n\n## Questions\n\n### Why?\n\nSo.\n')
    expect(await lastmodOfTool(top)).toBeUndefined()
  })

  it('lets git win where both are there, and reads the same file from a path with the system\'s separators', async () => {
    const top = layout()
    const env = { ...process.env, GIT_CONFIG_GLOBAL: '/dev/null', GIT_CONFIG_SYSTEM: '/dev/null', GIT_AUTHOR_NAME: 't', GIT_AUTHOR_EMAIL: 't@example.org', GIT_COMMITTER_NAME: 't', GIT_COMMITTER_EMAIL: 't@example.org' }
    execFileSync('git', ['-C', top, 'init', '-q', '-b', 'main'], { env })
    execFileSync('git', ['-C', top, 'add', 'docs'], { env })
    execFileSync('git', ['-C', top, '-c', 'commit.gpgsign=false', 'commit', '-q', '-m', 'docs'], { env: { ...env, GIT_AUTHOR_DATE: '2026-01-10T12:00:00+00:00', GIT_COMMITTER_DATE: '2026-01-10T12:00:00+00:00' } })
    writeFileSync(join(top, '.docs-dates.json'), JSON.stringify({ version: 1, dates: { 'docs/index.md': '2026-02-03' } }))

    expect(await lastmodOfHome(top)).toBe('2026-01-10')
    expect(datesFromFile(join(top, '.docs-dates.json'), top)?.of(join(top, 'docs', '..', 'docs', 'index.md'))).toBe('2026-02-03')
    expect(datesFromFile(join(top, 'missing.json'), top)).toBeUndefined()
  })

  it('is written by scripts/docs-dates.mjs with the code the build uses, and refuses where there is no history', () => {
    const script = join(APP, 'scripts', 'docs-dates.mjs')
    const out = mkdtempSync(join(tmpdir(), 'docs-dates-out-'))
    directories.push(out)
    const run = () => execFileSync('node', [script, join(out, 'dates.json')], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] })
    // this checkout may be shallow (a CI one): then the script says so and exits non-zero, which is its point
    try {
      expect(run()).toContain('wrote the dates of')
      const written = JSON.parse(readFileSync(join(out, 'dates.json'), 'utf8'))
      expect(written.version).toBe(1)
      expect(Object.keys(written.dates)).toContain('docs/index.md')
      // the intros the pages of the tools include are dated as well
      expect(Object.keys(written.dates).some(name => name.startsWith('app/i18n/about/') && name.endsWith('.en.md'))).toBe(true)
      expect(Object.values(written.dates).every(day => /^\d{4}-\d{2}-\d{2}$/.test(day as string))).toBe(true)
      // and the build reads it: the same dates as git gives it
      const read = datesFromFile(join(out, 'dates.json'), join(APP, '..'))!
      expect(read.of(join(APP, '..', 'docs', 'index.md'))).toBe(written.dates['docs/index.md'])
    }
    catch (error) {
      expect((error as { status?: number }).status, String(error)).toBe(1)
      expect(String((error as { stderr?: string }).stderr)).toContain('no git history')
    }
  })
})

describe('the day of the app\'s release', () => {
  const CHANGELOG = `# Changelog

## [Unreleased]

## [0.62.0] - 2026-12-08

### Added

- something

## [0.61.1] - 2026-12-05

- else
`

  it('is the date the changelog gives the version of the build', () => {
    expect(releaseDate(CHANGELOG, '0.62.0')).toBe('2026-12-08')
    expect(releaseDate(CHANGELOG, '0.61.1')).toBe('2026-12-05')
  })

  it('is none for a version that is not a released section', () => {
    expect(releaseDate(CHANGELOG, '0.63.0')).toBeUndefined()
    expect(releaseDate(CHANGELOG, '0.6')).toBeUndefined()
    expect(releaseDate(CHANGELOG, '0.62.x')).toBeUndefined()
  })

  it('is none where there are entries under Unreleased: the build holds changes no date names', () => {
    const unreleased = CHANGELOG.replace('## [Unreleased]\n', '## [Unreleased]\n\n### Fixed\n\n- a change\n')
    expect(releaseDate(unreleased, '0.62.0')).toBeUndefined()
  })

  it('has entries to release where there is an entry file, and not with the folder empty or gone', () => {
    const folder = mkdtempSync(join(tmpdir(), 'changelog-d-'))
    try {
      expect(hasPendingEntries(join(folder, 'app'))).toBe(false)
      expect(hasPendingEntries(folder)).toBe(false)
      writeFileSync(join(folder, '5243.fixed.md'), '- a change (GH-5243)\n')
      expect(hasPendingEntries(folder)).toBe(true)
    }
    finally {
      rmSync(folder, { recursive: true, force: true })
    }
  })
})
