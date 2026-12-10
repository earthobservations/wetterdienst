import type { SeoProvider } from '../../shared/utils/seo'
import { describe, expect, it } from 'vitest'
import { applySeoHead, message, pageOfRequestPath, seoHead, withoutTagsOf } from '../../server/utils/seoHead'
import { DEFAULT_LOCALE, LOCALES, localizedPath } from '../../shared/utils/locales'
import { alternateLinks, canonicalUrl, DEFAULT_SITE_URL, SEO_ROUTES, sitemapXml } from '../../shared/utils/seo'

// A URL for each language (GH-4669): the head of every page in every language says the page's own language (`lang`, `og:locale`), is its own canonical,
// and names the page's versions in every language (`hreflang`, `x-default` the English page). The server writes it for the URL that was asked for, so a
// crawler that follows `/de/about` reads the German page and the tags of the German page.

const ORIGIN = DEFAULT_SITE_URL
const DWD: SeoProvider = { provider: 'dwd', name_english: 'German Weather Service', country: 'Germany', country_code: 'DE', networks: [{ kind: 'observation' }, { kind: 'forecast' }] }

/** The `<link rel="alternate" hreflang>` tags of a head: language and address */
function alternates(tags: string): Array<[string, string]> {
  return [...tags.matchAll(/<link rel="alternate" hreflang="([^"]+)" href="([^"]+)">/g)].map(match => [match[1]!, match[2]!])
}

const tag = (tags: string, pattern: RegExp) => pattern.exec(tags)?.[1]

describe('the page a request path is', () => {
  it('takes the prefix off, and says the language', () => {
    expect(pageOfRequestPath('/de/about')).toEqual({ locale: 'de', path: '/about', page: true })
    expect(pageOfRequestPath('/about')).toEqual({ locale: 'en', path: '/about', page: true })
    expect(pageOfRequestPath('/de/')).toEqual({ locale: 'de', path: '/', page: true })
    expect(pageOfRequestPath('/de-hh/providers/dwd/?x=1')).toEqual({ locale: 'de-hh', path: '/providers/dwd', page: true })
    expect(pageOfRequestPath('/docs/usage/python-api')).toEqual({ locale: 'en', path: '/docs/usage/python-api', page: true })
    expect(pageOfRequestPath('/widget?station=1')).toEqual({ locale: 'en', path: '/widget', page: true })
  })

  it('knows that the documentation and the widget have no URL in another language', () => {
    expect(pageOfRequestPath('/de/docs/usage/python-api')).toEqual({ locale: 'de', path: '/de/docs/usage/python-api', page: false })
    expect(pageOfRequestPath('/fr/widget')).toEqual({ locale: 'fr', path: '/fr/widget', page: false })
  })
})

describe('the head of a page in each language', () => {
  for (const { code, tag: lang, ogLocale } of LOCALES) {
    describe(code, () => {
      const prefix = code === DEFAULT_LOCALE ? '' : `/${code}`
      const head = seoHead('/about', code, ORIGIN)

      it('is in the language: `lang`, `og:locale`, title and description', () => {
        expect(head.lang).toBe(lang)
        expect(tag(head.tags, /<meta property="og:locale" content="([^"]*)">/)).toBe(ogLocale)
        expect(head.title).toBe(`${message(code, 'about.title')} - Wetterdienst`)
        expect(tag(head.tags, /<meta name="description" content="([^"]*)">/)).toBe(message(code, 'seo.pages.about'))
      })

      it('is its own canonical, and `og:url`', () => {
        expect(tag(head.tags, /<link rel="canonical" href="([^"]*)">/)).toBe(`${ORIGIN}${prefix}/about`)
        expect(tag(head.tags, /<meta property="og:url" content="([^"]*)">/)).toBe(`${ORIGIN}${prefix}/about`)
        expect(head.tags.match(/rel="canonical"/g)).toHaveLength(1)
      })

      it('has the same hreflang set as every other language of the page: each language once, and x-default the English page', () => {
        const set = alternates(head.tags)
        expect(set).toHaveLength(LOCALES.length + 1)
        expect(set).toEqual(alternates(seoHead('/about', 'en', ORIGIN).tags))
        expect(Object.fromEntries(set)).toEqual({
          ...Object.fromEntries(LOCALES.map(locale => [locale.tag, `${ORIGIN}${localizedPath(locale.code, '/about')}`])),
          'x-default': `${ORIGIN}/about`,
        })
        // the page names itself
        expect(set.map(([, href]) => href)).toContain(`${ORIGIN}${prefix}/about`)
        expect(new Set(set.map(([hreflang]) => hreflang)).size).toBe(set.length)
      })

      it('has the home page of the language at its own address, and in its structured data', () => {
        const home = seoHead('/', code, ORIGIN)
        const url = `${ORIGIN}${code === DEFAULT_LOCALE ? '/' : `/${code}`}`
        expect(tag(home.tags, /<link rel="canonical" href="([^"]*)">/)).toBe(url)
        expect(home.jsonLd).toContain(`"inLanguage":"${lang}"`)
        expect(home.jsonLd).toContain(`"url":"${url}"`)
        // the node's id is the site's, the same in every language
        expect(home.jsonLd).toContain(`"@id":"${ORIGIN}/#website"`)
        expect(alternates(home.tags).find(([hreflang]) => hreflang === 'x-default')?.[1]).toBe(`${ORIGIN}/`)
      })

      it('has a breadcrumb trail in the language, with the canonical addresses of the language', () => {
        expect(head.jsonLd).toContain(`"item":"${ORIGIN}${code === DEFAULT_LOCALE ? '/' : `/${code}`}"`)
        expect(head.jsonLd).toContain(`"item":"${ORIGIN}${prefix}/about"`)
        expect(head.jsonLd).toContain(`"name":${JSON.stringify(message(code, 'about.title'))}`)
        // the path the block names is the page's in this language: the page removes the block when the visitor leaves it
        expect(head.jsonLd).toContain(`data-path="${prefix}/about"`)
      })

      it('has a provider\'s page in the language, with its alternates', () => {
        const provider = seoHead('/providers/dwd', code, ORIGIN, [DWD])
        expect(tag(provider.tags, /<link rel="canonical" href="([^"]*)">/)).toBe(`${ORIGIN}${prefix}/providers/dwd`)
        expect(alternates(provider.tags)).toHaveLength(LOCALES.length + 1)
        expect(alternates(provider.tags).find(([hreflang]) => hreflang === 'x-default')?.[1]).toBe(`${ORIGIN}/providers/dwd`)
        expect(provider.lang).toBe(lang)
      })

      it('has every page of the index at its own address, with the language set', () => {
        for (const route of SEO_ROUTES) {
          const page = seoHead(route.path, code, ORIGIN)
          expect(tag(page.tags, /<link rel="canonical" href="([^"]*)">/), route.path).toBe(`${ORIGIN}${localizedPath(code, route.path)}`)
          expect(alternates(page.tags), route.path).toHaveLength(LOCALES.length + 1)
        }
      })
    })
  }

  it('has the alias of a page canonical to the page, in the language', () => {
    expect(tag(seoHead('/privacy', 'de', ORIGIN).tags, /<link rel="canonical" href="([^"]*)">/)).toBe(`${ORIGIN}/de/datenschutz`)
    expect(alternates(seoHead('/privacy', 'fr', ORIGIN).tags).find(([hreflang]) => hreflang === 'x-default')?.[1]).toBe(`${ORIGIN}/datenschutz`)
  })

  it('tells Low German as `nds` and not as German: no two languages share a tag', () => {
    const set = alternates(seoHead('/about', 'en', ORIGIN).tags)
    expect(set.find(([, href]) => href === `${ORIGIN}/de-hh/about`)?.[0]).toBe('nds')
    expect(set.find(([, href]) => href === `${ORIGIN}/de/about`)?.[0]).toBe('de')
  })

  it('uses the address of the instance for every URL', () => {
    const own = seoHead('/about', 'de', 'https://weather.example.org/')
    expect(alternates(own.tags).every(([, href]) => href.startsWith('https://weather.example.org/'))).toBe(true)
    expect(own.tags).not.toContain('wetterdienst.eobs.org')
  })

  it('has no alternates and one canonical for the documentation, which is English', () => {
    const docs = [{ route: '/docs/usage/python-api', title: 'Python API', seoTitle: 'Python API', description: 'The Python API.' }]
    const head = seoHead('/docs/usage/python-api', 'en', ORIGIN, [], docs)
    expect(alternates(head.tags)).toEqual([])
    expect(tag(head.tags, /<link rel="canonical" href="([^"]*)">/)).toBe(`${ORIGIN}/docs/usage/python-api`)
    expect(alternateLinks(ORIGIN, '/docs/usage/python-api')).toEqual([])
    expect(alternateLinks(ORIGIN, '/docs')).toEqual([])
    expect(canonicalUrl(ORIGIN, '/docs/usage/python-api', 'de')).toBe(`${ORIGIN}/docs/usage/python-api`)
  })

  it('has none for the widget and the settings, which are out of the index in every language', () => {
    for (const code of ['en', 'de', 'fr'] as const) {
      for (const path of ['/widget', '/settings']) {
        const head = seoHead(path, code, ORIGIN)
        expect(alternates(head.tags), `${code} ${path}`).toEqual([])
        expect(head.tags).toContain('<meta name="robots" content="noindex">')
        expect(head.tags).not.toContain('rel="canonical"')
      }
    }
  })
})

describe('the tags of the page and of the shell', () => {
  it('are written once: the page\'s own alternates are replaced by the server\'s, which carry the same address', () => {
    const own = alternateLinks(ORIGIN, '/about').map(link => `<link nonce="x" rel="alternate" hreflang="${link.hreflang}" href="${link.href}">`).join('')
    const head = seoHead('/about', 'en', ORIGIN)
    const sections = { head: [`<title>About</title>${own}<link nonce="x" rel="canonical" href="${ORIGIN}/about">`], bodyPrepend: [] as string[], htmlAttrs: [] as string[] }

    applySeoHead(sections, head)

    const written = sections.head.join('')
    expect(written.match(/rel="alternate"/g)).toHaveLength(LOCALES.length + 1)
    expect(written.match(/rel="canonical"/g)).toHaveLength(1)
    expect(sections.htmlAttrs).toEqual(['lang="en"'])
  })

  it('are not mixed up between languages: an alternate of another language is not taken for the page\'s own', () => {
    const part = '<link rel="alternate" hreflang="de" href="https://x.test/de/about"><link rel="alternate" hreflang="fr" href="https://x.test/fr/about"><link rel="alternate" type="application/rss+xml" href="/feed">'
    const written = '<link rel="alternate" hreflang="de" href="https://y.test/de/about">'
    expect(withoutTagsOf(part, written)).toBe('<link rel="alternate" hreflang="fr" href="https://x.test/fr/about"><link rel="alternate" type="application/rss+xml" href="/feed">')
  })

  it('give the language tag as `lang`, and the language of the page is not the cookie\'s', () => {
    const sections = { head: ['<title>x</title>'], bodyPrepend: [] as string[], htmlAttrs: [] as string[] }
    applySeoHead(sections, seoHead('/about', 'de-hh', ORIGIN))
    expect(sections.htmlAttrs).toEqual(['lang="nds"'])
  })
})

describe('the sitemap with the alternates', () => {
  const xml = sitemapXml(ORIGIN, ['dwd'], { docs: [{ route: '/docs', title: 'Documentation', seoTitle: 'Documentation', description: 'The docs.' }] })
  const urls = [...xml.matchAll(/<url><loc>([^<]+)<\/loc>(?:<lastmod>[^<]+<\/lastmod>)?((?:<xhtml:link [^>]*\/>)*)<\/url>/g)]
    .map(match => ({ loc: match[1]!, links: [...match[2]!.matchAll(/<xhtml:link rel="alternate" hreflang="([^"]+)" href="([^"]+)"\/>/g)].map(link => [link[1]!, link[2]!] as const) }))

  it('declares the namespace of `xhtml:link`', () => {
    expect(xml).toContain('xmlns:xhtml="http://www.w3.org/1999/xhtml"')
  })

  it('lists every language of a page, each with all of them and x-default, itself included', () => {
    const about = urls.filter(url => url.links.some(([, href]) => href === `${ORIGIN}/about`) && url.loc.endsWith('/about'))
    expect(about.map(url => url.loc).sort()).toEqual(LOCALES.map(locale => `${ORIGIN}${localizedPath(locale.code, '/about')}`).sort())
    for (const url of about) {
      expect(url.links).toHaveLength(LOCALES.length + 1)
      expect(url.links).toEqual(alternateLinks(ORIGIN, '/about').map(link => [link.hreflang, link.href]))
      expect(url.links.map(([, href]) => href)).toContain(url.loc)
    }
  })

  it('has the same alternates in the sitemap as in the head of the page, for every page and provider', () => {
    for (const url of urls.filter(entry => entry.links.length > 0)) {
      const { locale, path } = pageOfRequestPath(new URL(url.loc).pathname)
      expect(alternates(seoHead(path, locale, ORIGIN, [DWD]).tags), url.loc).toEqual(url.links)
    }
  })

  it('has every alternate return the link: if A names B, B names A', () => {
    const byLoc = new Map(urls.map(url => [url.loc, url.links.map(([, href]) => href).sort()]))
    for (const url of urls.filter(entry => entry.links.length > 0)) {
      for (const [, href] of url.links) {
        if (href === `${ORIGIN}${new URL(href).pathname}` && byLoc.has(href))
          expect(byLoc.get(href), `${href} names ${url.loc}`).toContain(url.loc)
      }
    }
  })

  it('lists the documentation once, with no alternates', () => {
    const docs = urls.filter(url => url.loc === `${ORIGIN}/docs`)
    expect(docs).toHaveLength(1)
    expect(docs[0]!.links).toEqual([])
    expect(urls.some(url => url.loc.includes('/de/docs'))).toBe(false)
  })

  it('lists the provider page in every language', () => {
    for (const { code } of LOCALES)
      expect(urls.map(url => url.loc)).toContain(`${ORIGIN}${localizedPath(code, '/providers/dwd')}`)
  })

  it('has the URLs of every language of every page once: pages times languages, plus the documentation', () => {
    expect(urls).toHaveLength((SEO_ROUTES.length + 1) * LOCALES.length + 1)
    expect(new Set(urls.map(url => url.loc)).size).toBe(urls.length)
  })
})
