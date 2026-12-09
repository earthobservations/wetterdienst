import { describe, expect, it } from 'vitest'
import { acceptLanguageToRenderFor, NO_HEADER_LOCALE, parseAcceptLanguage, pickLocale, pickRequestLocale } from '../../shared/utils/language'
import { DEFAULT_LOCALE, isLocaleCode, LANGUAGE_COOKIE, LOCALES } from '../../shared/utils/locales'

// The language the app opens in (GH-4106), which the server writes the head of the shell in. The rule is the one
// `@nuxtjs/i18n` applies in the browser (nuxt.config.ts `detectBrowserLanguage`): the `wd_lang` cookie if it names a
// locale, else the browser's first language that a locale matches, else German. `tests/e2e/seo-language.spec.ts`
// holds the server's answer to the page's, in a browser; this pins the rule and the header's reading.

describe('the languages of an Accept-Language header', () => {
  it('are listed by weight, then by position', () => {
    expect(parseAcceptLanguage('en-GB,en;q=0.9,de;q=0.8')).toEqual(['en-GB', 'en', 'de'])
    expect(parseAcceptLanguage('de;q=0.5, fr;q=0.9, en')).toEqual(['en', 'fr', 'de'])
    expect(parseAcceptLanguage('de;q=0.9, fr;q=0.9')).toEqual(['de', 'fr'])
  })

  it('leave out a language of weight 0, the wildcard and what is empty', () => {
    expect(parseAcceptLanguage('en;q=0, de')).toEqual(['de'])
    expect(parseAcceptLanguage('*')).toEqual([])
    expect(parseAcceptLanguage('')).toEqual([])
    expect(parseAcceptLanguage(undefined)).toEqual([])
    expect(parseAcceptLanguage(',,de,')).toEqual(['de'])
  })
})

describe('the language the app opens in', () => {
  it('is German for a browser with no language at all, which is the app\'s fallback', () => {
    expect(pickLocale(undefined, parseAcceptLanguage(undefined))).toBe('de')
    expect(DEFAULT_LOCALE).toBe('de')
  })

  it('is the first language of the browser that the app has', () => {
    expect(pickLocale(undefined, parseAcceptLanguage('en-US,en;q=0.9'))).toBe('en')
    expect(pickLocale(undefined, parseAcceptLanguage('de-AT,de;q=0.9'))).toBe('de')
    expect(pickLocale(undefined, parseAcceptLanguage('fr-CH, de;q=0.8'))).toBe('fr')
    expect(pickLocale(undefined, parseAcceptLanguage('pt-BR,pt;q=0.9,en-US;q=0.8'))).toBe('en')
    expect(pickLocale(undefined, parseAcceptLanguage('en;q=0.9,de;q=0.5'))).toBe('en')
    expect(pickLocale(undefined, parseAcceptLanguage('de;q=0.9'))).toBe('de')
  })

  it('is German for languages the app has none of', () => {
    expect(pickLocale(undefined, parseAcceptLanguage('pt-BR,zh-Hans-CN;q=0.8'))).toBe('de')
  })

  it('is the language of the cookie over the browser\'s', () => {
    expect(pickLocale('fr', ['en-US'])).toBe('fr')
    expect(pickLocale('de-hh', ['en-US'])).toBe('de-hh')
    expect(pickLocale('en', [])).toBe('en')
  })

  it('ignores a cookie that names no locale of the app, as the module does', () => {
    expect(pickLocale('xx', ['en-US'])).toBe('en')
    expect(pickLocale('', ['fr'])).toBe('fr')
    // the module takes the code as it is written
    expect(pickLocale('EN', ['fr'])).toBe('fr')
  })

  it('never answers the dialect for a browser\'s de-DE, which the visitor picks on purpose', () => {
    expect(pickLocale(undefined, ['de-DE'])).toBe('de')
    expect(pickLocale(undefined, ['de-hh'])).toBe('de')
  })

  it('has a code of the table for every answer', () => {
    for (const { code } of LOCALES)
      expect(isLocaleCode(pickLocale(code, []))).toBe(true)
    expect(LANGUAGE_COOKIE).toBe('wd_lang')
  })
})

describe('the language the server writes the head in', () => {
  it('is English for a request with no header, as a crawler sends (deliberate: its rendered page is English)', () => {
    expect(NO_HEADER_LOCALE).toBe('en')
    expect(pickRequestLocale(undefined, undefined)).toBe('en')
    expect(pickRequestLocale(undefined, '')).toBe('en')
    expect(pickRequestLocale(undefined, '  ')).toBe('en')
  })

  it('is German for a header that names no language the app has, as the app falls back', () => {
    expect(pickRequestLocale(undefined, 'pt-BR,pt;q=0.9')).toBe('de')
    expect(pickRequestLocale(undefined, '*')).toBe('de')
  })

  it('is the app\'s answer for a header that names a language', () => {
    expect(pickRequestLocale(undefined, 'de')).toBe('de')
    expect(pickRequestLocale(undefined, 'en-GB,en;q=0.9,de;q=0.8')).toBe('en')
    expect(pickRequestLocale(undefined, 'fr-CH,de;q=0.8')).toBe('fr')
  })

  it('is the language of the cookie over both', () => {
    expect(pickRequestLocale('de', undefined)).toBe('de')
    expect(pickRequestLocale('fr', 'pt-BR')).toBe('fr')
    expect(pickRequestLocale('xx', undefined)).toBe('en')
    expect(pickRequestLocale('xx', 'pt-BR')).toBe('de')
  })
})

describe('the Accept-Language a page is rendered for (GH-4668)', () => {
  it('is English for a request with neither a cookie that names a locale nor a header, which is what the head says for it', () => {
    expect(acceptLanguageToRenderFor(undefined, undefined)).toBe(NO_HEADER_LOCALE)
    expect(acceptLanguageToRenderFor(undefined, '')).toBe(NO_HEADER_LOCALE)
    expect(acceptLanguageToRenderFor(undefined, '  ')).toBe(NO_HEADER_LOCALE)
    expect(acceptLanguageToRenderFor('xx', undefined)).toBe(NO_HEADER_LOCALE)
  })

  it('leaves a request as it is where the module reads what the head reads: a list in order, a cookie it reads first', () => {
    expect(acceptLanguageToRenderFor(undefined, 'de-DE,de')).toBeUndefined()
    // the weights are read by the head and not by the module: the order of a browser's header is the order of its weights, and is written without them
    expect(acceptLanguageToRenderFor(undefined, 'de-DE,de;q=0.9')).toBe('de-DE,de')
    expect(acceptLanguageToRenderFor(undefined, 'pt-BR')).toBeUndefined()
    expect(acceptLanguageToRenderFor(undefined, 'en-GB,en')).toBeUndefined()
    expect(acceptLanguageToRenderFor('de', undefined)).toBeUndefined()
    expect(acceptLanguageToRenderFor('fr', 'pt-BR')).toBeUndefined()
  })

  it('makes the module choose what the head says: the header it asks for is the language the head is written in', () => {
    for (const [cookie, header] of [[undefined, undefined], [undefined, ''], ['xx', undefined]] as const) {
      const given = acceptLanguageToRenderFor(cookie, header)
      expect(pickLocale(cookie, parseAcceptLanguage(given))).toBe(pickRequestLocale(cookie, header))
    }
    // a header the module and the head read differently (weights, a language of weight 0, spaces) is given the order the head reads
    for (const header of ['fr;q=0,en', 'en;q=0.1,de;q=0.9', 'xx, en', 'pt-BR;q=0.2, fr-CH;q=0.9', '*', 'fr;q=0', 'fr;q=0, *', 'en;q=0,de;q=0']) {
      // as the plugin applies it (a value that is there replaces the header), and as the module reads it: in the order written, weights ignored, `*` no language
      const given = acceptLanguageToRenderFor(undefined, header) || header
      const read = given.split(',').map(part => part.split(';')[0]!).filter(tag => tag !== '' && tag !== '*')
      expect(pickLocale(undefined, read), header).toBe(pickRequestLocale(undefined, header))
    }
  })
})
