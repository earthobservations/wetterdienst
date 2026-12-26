import type { SeoProvider } from '../../shared/utils/seo'
import { runInNewContext } from 'node:vm'
import { describe, expect, it } from 'vitest'
import { applySeoHead, seoHead } from '../../server/utils/seoHead'
import { languageMoveScript } from '../../shared/utils/language-move'
import { DEFAULT_LOCALE, LANGUAGE_COOKIE, LOCALES } from '../../shared/utils/locales'
import { DEFAULT_SITE_URL, NOT_INDEXED, SEO_ROUTES } from '../../shared/utils/seo'

// A visitor who picked a language is taken to it before the page starts (GH-4669): the server sends the page of an address with no prefix with a script that reads the
// cookie of the pick and replaces the address with the page in the language. The script is run here with a stand-in for the browser's `document` and `location`; the
// pages it is sent with are those of `seoHead`. `tests/e2e/locale-urls.spec.ts` drives it in a browser, under the app's content security policy.

/** Runs the script for a page, and answers what it did to the address */
function run(cookie: string, location: { pathname: string, search?: string, hash?: string }): { replaced: string[], error?: unknown } {
  const replaced: string[] = []
  try {
    runInNewContext(languageMoveScript(), {
      document: { cookie },
      location: { search: '', hash: '', ...location, replace: (to: string) => replaced.push(to) },
    })
  }
  catch (error) {
    return { replaced, error }
  }
  return { replaced }
}

describe('the script that moves a page to the language of the pick', () => {
  it('replaces the address with the same page in the language, keeping the query and the anchor', () => {
    expect(run(`${LANGUAGE_COOKIE}=de`, { pathname: '/glossary' }).replaced).toEqual(['/de/glossary'])
    expect(run(`${LANGUAGE_COOKIE}=fr`, { pathname: '/explorer', search: '?mode=station&stations=1', hash: '#top' }).replaced).toEqual(['/fr/explorer?mode=station&stations=1#top'])
    expect(run(`${LANGUAGE_COOKIE}=de-hh`, { pathname: '/providers/dwd' }).replaced).toEqual(['/de-hh/providers/dwd'])
    expect(run(`${LANGUAGE_COOKIE}=pl`, { pathname: '/about/' }).replaced).toEqual(['/pl/about/'])
  })

  it('moves the home page to `/de`, with no slash', () => {
    expect(run(`${LANGUAGE_COOKIE}=de`, { pathname: '/', search: '?ask=rain' }).replaced).toEqual(['/de?ask=rain'])
    expect(run(`${LANGUAGE_COOKIE}=de`, { pathname: '/' }).replaced).toEqual(['/de'])
  })

  it('finds the cookie among others, and reads its value as the browser wrote it', () => {
    expect(run(`a=1; ${LANGUAGE_COOKIE}=nl; wd_settings=%7B%7D`, { pathname: '/map' }).replaced).toEqual(['/nl/map'])
    expect(run(`xwd_lang_pick=de`, { pathname: '/map' }).replaced).toEqual([])
    expect(run(`${LANGUAGE_COOKIE}=d%65`, { pathname: '/map' }).replaced).toEqual(['/de/map'])
  })

  it('does nothing for no cookie, English, a value that is no language of the app, and the cookie of before', () => {
    for (const cookie of ['', 'a=1', `${LANGUAGE_COOKIE}=`, `${LANGUAGE_COOKIE}=en`, `${LANGUAGE_COOKIE}=xx`, `${LANGUAGE_COOKIE}=DE`, `${LANGUAGE_COOKIE}=de/x`, `${LANGUAGE_COOKIE}=%E0%A4%A`, 'wd_lang=de', `${LANGUAGE_COOKIE}=constructor`]) {
      const { replaced, error } = run(cookie, { pathname: '/glossary' })
      expect(replaced, cookie).toEqual([])
      expect(error, cookie).toBeUndefined()
    }
  })

  it('writes an address on the same origin only: the prefix comes first', () => {
    const { replaced } = run(`${LANGUAGE_COOKIE}=de`, { pathname: '//evil.example/x' })
    expect(replaced).toEqual(['/de//evil.example/x'])
    expect(replaced[0]).toMatch(/^\/de\//)
  })

  it('is plain text with no `</script>` and no dependency on the app', () => {
    const script = languageMoveScript()
    // nothing that ends the element or opens a comment
    expect(script).not.toMatch(/<\/|<!--/)
    expect(script).not.toMatch(/\bimport\b|\brequire\b|window\./)
    expect(script.length).toBeLessThan(500)
    // every language of the app but English
    for (const { code } of LOCALES)
      expect(script.includes(`"${code}"`), code).toBe(code !== DEFAULT_LOCALE)
  })
})

describe('the pages that are sent with the script', () => {
  const sent = (path: string, locale: 'en' | 'de' = 'en', providers: SeoProvider[] = []) => seoHead(path, locale, DEFAULT_SITE_URL, providers).earlyScript !== ''
  const DWD: SeoProvider = { provider: 'dwd', name_english: 'German Weather Service', country: 'Germany', country_code: 'DE', networks: [{ kind: 'observation' }] }

  it('are the pages of the index at an address with no prefix', () => {
    for (const route of SEO_ROUTES)
      expect(sent(route.path), route.path).toBe(true)
    expect(sent('/privacy')).toBe(true)
    expect(sent('/Glossary/')).toBe(true)
  })

  it('are the settings, which are in no index, and the pages of the providers', () => {
    expect(sent('/settings')).toBe(true)
    expect(sent('/providers/dwd', 'en', [DWD])).toBe(true)
  })

  it('are the page of a provider also where the server has no list yet, or the list has it not (GH-4909)', () => {
    expect(sent('/providers/dwd')).toBe(true)
    expect(sent('/providers/nowhere', 'en', [DWD])).toBe(true)
    expect(sent('/providers/dwd', 'de')).toBe(false)
  })

  it('are not an address that has a prefix, so the script cannot run twice', () => {
    for (const route of SEO_ROUTES)
      expect(sent(route.path, 'de'), route.path).toBe(false)
    expect(sent('/settings', 'de')).toBe(false)
  })

  it('are not the documentation, the widget, or an address that is no page', () => {
    for (const path of ['/docs', '/docs/usage/python-api', '/widget', '/nothing-here', '/api/values', '/mcp/v1', '/robots.txt', '/sitemap.xml', '/llms.txt', '/stripes.svg'])
      expect(sent(path), path).toBe(false)
    expect(Object.keys(NOT_INDEXED)).toContain('/widget')
  })

  it('go first in the head, as an element of its own, and nowhere else', () => {
    const sections = { head: ['<meta charset="utf-8"><title>x</title>'], bodyPrepend: [] as string[], htmlAttrs: [] as string[] }
    applySeoHead(sections, seoHead('/about', 'en', DEFAULT_SITE_URL))
    expect(sections.head[0]).toBe(`<script>${languageMoveScript()}</script>`)
    expect(sections.head.join('').toLowerCase().split('<script>')).toHaveLength(2)

    const none = { head: ['<meta charset="utf-8">'], bodyPrepend: [] as string[], htmlAttrs: [] as string[] }
    applySeoHead(none, seoHead('/de/about', 'de', DEFAULT_SITE_URL))
    expect(none.head.join('').toLowerCase()).not.toContain('<script')
  })
})
