import { describe, expect, it } from 'vitest'
import { pickLocale } from '../../shared/utils/language'
import { DEFAULT_LOCALE, isLocaleCode, isLocalizedPath, LANGUAGE_COOKIE, LEGACY_LANGUAGE_COOKIE, LOCALES, localizedPath, scrollsBetween, splitLocalePath } from '../../shared/utils/locales'

// The language of the URLs (GH-4669). English has no prefix and the other ten languages have one; the language of a page is the language of its URL, never
// one the browser asks for. `pickLocale` is left for the widget, which has no prefix and no chrome of the visitor's own: the remembered pick, else the
// browser's language. `tests/e2e/locale-urls.spec.ts` drives the URLs in a browser.

describe('the language of the URLs with no prefix', () => {
  it('is English, which is the x-default of every page', () => {
    expect(DEFAULT_LOCALE).toBe('en')
  })

  it('has a prefix for each of the other languages, which is the code of the cookie', () => {
    expect(LOCALES.map(locale => locale.code).filter(code => code !== DEFAULT_LOCALE)).toHaveLength(10)
    // a new name: the cookie the module wrote for every visitor (`wd_lang`) was a guess, and is no pick
    expect(LANGUAGE_COOKIE).toBe('wd_lang_pick')
    expect(LEGACY_LANGUAGE_COOKIE).toBe('wd_lang')
    expect(LANGUAGE_COOKIE).not.toBe(LEGACY_LANGUAGE_COOKIE)
  })

  it('has a language tag that tells the languages apart, for `lang` and `hreflang`', () => {
    const tags = LOCALES.map(locale => locale.tag)
    expect(new Set(tags).size).toBe(tags.length)
    // Hamburgisch is Low German, not a region of German
    expect(LOCALES.find(locale => locale.code === 'de-hh')?.tag).toBe('nds')
    expect(LOCALES.find(locale => locale.code === 'de-hh')?.ogLocale).toBe('nds_DE')
    for (const locale of LOCALES)
      expect(locale.ogLocale, locale.code).toMatch(/^[a-z]{2,3}_[A-Z]{2}$/)
  })
})

describe('the language a path names', () => {
  it('is the prefix of the path, and the page without it', () => {
    expect(splitLocalePath('/de/about')).toEqual({ locale: 'de', path: '/about' })
    expect(splitLocalePath('/de-hh/providers/dwd')).toEqual({ locale: 'de-hh', path: '/providers/dwd' })
    expect(splitLocalePath('/fr')).toEqual({ locale: 'fr', path: '/' })
    expect(splitLocalePath('/fr/')).toEqual({ locale: 'fr', path: '/' })
    expect(splitLocalePath('/pl?ask=rain')).toEqual({ locale: 'pl', path: '/?ask=rain' })
    expect(splitLocalePath('/cs/explorer?mode=station#top')).toEqual({ locale: 'cs', path: '/explorer?mode=station#top' })
  })

  it('is English for a path with no prefix, and for English\'s own, which is no page', () => {
    expect(splitLocalePath('/about')).toEqual({ locale: 'en', path: '/about' })
    expect(splitLocalePath('/')).toEqual({ locale: 'en', path: '/' })
    expect(splitLocalePath('/en/about')).toEqual({ locale: 'en', path: '/en/about' })
  })

  it('takes only a whole segment that names a language', () => {
    expect(splitLocalePath('/deutsch')).toEqual({ locale: 'en', path: '/deutsch' })
    expect(splitLocalePath('/de-x/about')).toEqual({ locale: 'en', path: '/de-x/about' })
    expect(splitLocalePath('/dex')).toEqual({ locale: 'en', path: '/dex' })
    expect(splitLocalePath('/docs/de/x')).toEqual({ locale: 'en', path: '/docs/de/x' })
  })

  it('reads the prefix as the router does, in any case', () => {
    expect(splitLocalePath('/DE/about')).toEqual({ locale: 'de', path: '/about' })
  })

  it('is written back by `localizedPath`', () => {
    for (const { code } of LOCALES) {
      for (const path of ['/', '/about', '/providers/dwd', '/explorer?mode=station#x', '/?ask=rain'])
        expect(splitLocalePath(localizedPath(code, path)), `${code} ${path}`).toEqual({ locale: code, path })
    }
    expect(localizedPath('de', '/about')).toBe('/de/about')
    expect(localizedPath('de', '/')).toBe('/de')
    expect(localizedPath('de', '/?ask=rain')).toBe('/de?ask=rain')
    expect(localizedPath('en', '/about')).toBe('/about')
    expect(localizedPath('en', '/')).toBe('/')
  })
})

describe('the pages that have a URL for each language', () => {
  it('are all but the documentation and the widget', () => {
    expect(isLocalizedPath('/about')).toBe(true)
    expect(isLocalizedPath('/')).toBe(true)
    expect(isLocalizedPath('/providers/dwd')).toBe(true)
    expect(isLocalizedPath('/api')).toBe(true)
    expect(isLocalizedPath('/docs')).toBe(false)
    expect(isLocalizedPath('/docs/usage/python-api')).toBe(false)
    expect(isLocalizedPath('/docs?x=1')).toBe(false)
    expect(isLocalizedPath('/widget')).toBe(false)
    expect(isLocalizedPath('/widget?station=10381&theme=dark')).toBe(false)
    expect(isLocalizedPath('/documents')).toBe(true)
    // the router takes `/Docs` for `/docs`
    expect(isLocalizedPath('/Docs/usage')).toBe(false)
    expect(isLocalizedPath('/WIDGET')).toBe(false)
  })
})

describe('the language of a page that has no prefix and none of its own, the widget\'s', () => {
  it('is English for a browser with no language at all', () => {
    expect(pickLocale(undefined, [])).toBe('en')
  })

  it('is the first language of the browser that the app has', () => {
    expect(pickLocale(undefined, ['en-US', 'en'])).toBe('en')
    expect(pickLocale(undefined, ['de-AT', 'de'])).toBe('de')
    expect(pickLocale(undefined, ['fr-CH', 'de'])).toBe('fr')
    expect(pickLocale(undefined, ['pt-BR', 'pt', 'de-DE'])).toBe('de')
  })

  it('is English for languages the app has none of', () => {
    expect(pickLocale(undefined, ['pt-BR', 'zh-Hans-CN'])).toBe('en')
  })

  it('is the language of the cookie over the browser\'s', () => {
    expect(pickLocale('fr', ['en-US'])).toBe('fr')
    expect(pickLocale('de-hh', ['en-US'])).toBe('de-hh')
    expect(pickLocale('en', ['de'])).toBe('en')
  })

  it('ignores a cookie that names no locale of the app', () => {
    expect(pickLocale('xx', ['fr'])).toBe('fr')
    expect(pickLocale('', ['fr'])).toBe('fr')
    expect(pickLocale('EN', ['fr'])).toBe('fr')
  })

  it('never answers the dialect for a browser\'s de-DE, which the visitor picks on purpose', () => {
    expect(pickLocale(undefined, ['de-DE'])).toBe('de')
    expect(pickLocale(undefined, ['de-hh'])).toBe('de')
  })

  it.each([
    ['en', 'en'],
    ['en-US', 'en'],
    ['en-GB', 'en'],
    ['de', 'de'],
    ['de-DE', 'de'],
    ['de-AT', 'de'],
    ['de-CH', 'de'],
    ['fr-CH', 'fr'],
    ['es-MX', 'es'],
    ['pl-PL', 'pl'],
    ['cs', 'cs'],
    ['da-DK', 'da'],
    ['nl-BE', 'nl'],
    ['lb', 'lb'],
    ['it-CH', 'it'],
    ['DE-at', 'de'],
    ['EN-gb', 'en'],
  ])('matches the tag %s of a browser to %s, region tags no locale spells out included', (tag, expected) => {
    expect(pickLocale(undefined, [tag])).toBe(expected)
  })

  it('keeps the browser\'s order between the languages it lists', () => {
    expect(pickLocale(undefined, ['pt-BR', 'fr-CA', 'en'])).toBe('fr')
    expect(pickLocale(undefined, ['de-AT', 'en-GB'])).toBe('de')
    expect(pickLocale(undefined, ['en-GB', 'de-AT'])).toBe('en')
  })

  it('has a code of the table for every answer', () => {
    for (const { code } of LOCALES)
      expect(isLocaleCode(pickLocale(code, []))).toBe(true)
  })
})

describe('whether going from one address to another scrolls', () => {
  const page = (path: string, hash = '', matched = [{}]) => ({ path, hash, matched })

  it('keeps the place between two languages of a page, with the anchor the page already has', () => {
    expect(scrollsBetween(page('/de/methods'), page('/methods'))).toBe(false)
    expect(scrollsBetween(page('/fr/methods', '#work-a'), page('/methods', '#work-a'))).toBe(false)
    expect(scrollsBetween(page('/methods'), page('/de/methods', '#work-a'))).toBe(false)
  })

  it('scrolls to an anchor that is new, in the same page or another language of it', () => {
    expect(scrollsBetween(page('/de/about', '#people'), page('/about'))).toBe(true)
    expect(scrollsBetween(page('/methods', '#work-b'), page('/methods', '#work-a'))).toBe(true)
  })

  it('scrolls to another page, and for the first page, as ever', () => {
    expect(scrollsBetween(page('/de/about'), page('/support'))).toBe(true)
    expect(scrollsBetween(page('/about'), page('/de/support'))).toBe(true)
    expect(scrollsBetween(page('/de'), page('/', '', []))).toBe(true)
  })
})
