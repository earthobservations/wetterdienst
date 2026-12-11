import { describe, expect, it } from 'vitest'
import { LOCALES } from '../../shared/utils/locales'
import { privacyLanguage, titleLanguage } from '../../shared/utils/title-language'

// The language of a page's title (GH-4724), which the route announcer is told: the page's own language except where the page is in another one.

describe('the language of the title', () => {
  it.each(['/docs', '/docs/', '/docs/usage/python-api', '/docs/data/provider/dwd/observation'])('is English on %s, whatever the page around it', (path) => {
    for (const { code, tag } of LOCALES)
      expect(titleLanguage(path, code, tag), `${code} ${path}`).toBe('en')
  })

  it('is the language of the text of the locale on the pages that follow it, `nds` for the Low German of `de-hh`', () => {
    for (const { code, tag } of LOCALES) {
      for (const path of ['/', '/glossary', '/about', '/providers', '/providers/dwd', '/explorer'])
        expect(titleLanguage(path, code, tag), `${code} ${path}`).toBe(tag)
    }
    expect(titleLanguage('/glossary', 'de-hh', 'nds')).toBe('nds')
  })

  it('does not tell the router\'s case from the path: `/Docs/usage` and `/Privacy` are the pages of `/docs/usage` and `/privacy`', () => {
    expect(titleLanguage('/Docs/usage/python-api', 'de', 'de')).toBe('en')
    expect(titleLanguage('/DOCS', 'de', 'de')).toBe('en')
    expect(titleLanguage('/Privacy', 'fr', 'fr')).toBe('en')
    expect(titleLanguage('/Datenschutz', 'de-hh', 'nds')).toBe('de')
  })

  it('does not take a page that only starts like the documentation for it', () => {
    expect(titleLanguage('/documentation', 'de', 'de')).toBe('de')
    expect(titleLanguage('/docsearch', 'fr', 'fr')).toBe('fr')
  })

  it('is the policy\'s on the privacy policy: German for the German locales, English for every other', () => {
    for (const path of ['/datenschutz', '/privacy', '/privacy/']) {
      for (const { code, tag } of LOCALES)
        expect(titleLanguage(path, code, tag), `${code} ${path}`).toBe(code === 'de' || code === 'de-hh' ? 'de' : 'en')
    }
  })

  it('has the policy\'s language for each locale, which the page writes its text in', () => {
    expect(privacyLanguage('de')).toBe('de')
    expect(privacyLanguage('de-hh')).toBe('de')
    expect(LOCALES.filter(locale => privacyLanguage(locale.code) === 'en').map(locale => locale.code)).toEqual(['en', 'fr', 'es', 'it', 'pl', 'nl', 'cs', 'da', 'lb'])
  })
})
