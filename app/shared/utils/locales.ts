// The languages of the app (GH-4106, GH-4669). One table for the browser and the server: `nuxt.config.ts` hands it to
// `@nuxtjs/i18n`, which gives every language its own URL (English unprefixed, the others `/de/...`), and the server
// writes the head of the shell in the language of the URL (`server/utils/seoHead.ts`). `nuxt.config.ts` reads this
// file before Nuxt exists, so it imports nothing of the app.

export interface AppLocale {
  /** The code of the locale: the value of the `wd_lang_pick` cookie and the prefix of its URLs */
  code: string
  /** The BCP 47 tag the browser's languages are matched against, and the numbers and dates are written in */
  language: string
  /** The BCP 47 tag of the language of the text: the `lang` of `<html>` and the `hreflang` of the page's alternates (`de-hh` is Low German, `nds`) */
  tag: string
  /** The value of `og:locale`: the language and the territory, with an underscore */
  ogLocale: string
  /** The name of the language, in that language */
  name: string
  /** The file of its catalog in `i18n/locales` */
  file: string
}

/** The locales of the app, in the order of the language menu. */
export const LOCALES = [
  { code: 'de', language: 'de-DE', tag: 'de', ogLocale: 'de_DE', name: 'Deutsch', file: 'de.json' },
  { code: 'en', language: 'en-GB', tag: 'en', ogLocale: 'en_GB', name: 'English', file: 'en.json' },
  { code: 'fr', language: 'fr-FR', tag: 'fr', ogLocale: 'fr_FR', name: 'Français', file: 'fr.json' },
  { code: 'es', language: 'es-ES', tag: 'es', ogLocale: 'es_ES', name: 'Español', file: 'es.json' },
  { code: 'it', language: 'it-IT', tag: 'it', ogLocale: 'it_IT', name: 'Italiano', file: 'it.json' },
  { code: 'pl', language: 'pl-PL', tag: 'pl', ogLocale: 'pl_PL', name: 'Polski', file: 'pl.json' },
  { code: 'nl', language: 'nl-NL', tag: 'nl', ogLocale: 'nl_NL', name: 'Nederlands', file: 'nl.json' },
  { code: 'cs', language: 'cs-CZ', tag: 'cs', ogLocale: 'cs_CZ', name: 'Čeština', file: 'cs.json' },
  { code: 'da', language: 'da-DK', tag: 'da', ogLocale: 'da_DK', name: 'Dansk', file: 'da.json' },
  { code: 'lb', language: 'lb-LU', tag: 'lb', ogLocale: 'lb_LU', name: 'Lëtzebuergesch', file: 'lb.json' },
  { code: 'de-hh', language: 'de-DE', tag: 'nds', ogLocale: 'nds_DE', name: 'Hamburgisch', file: 'de-hh.json' },
] as const satisfies readonly AppLocale[]

export type LocaleCode = typeof LOCALES[number]['code']

/**
 * The language of the URLs that have no prefix: English (GH-4669). `/about` is the English page, and the `x-default` of its alternates; the other
 * languages are prefixed (`/de/about`). Every link that was given out before the prefixes is an unprefixed one, so every one of them shows English.
 */
export const DEFAULT_LOCALE: LocaleCode = 'en'

/** The cookie that remembers the language a visitor picked: written by the picker alone (GH-4669), and the only one that moves anyone to a language. */
export const LANGUAGE_COOKIE = 'wd_lang_pick'

/**
 * The cookie `@nuxtjs/i18n` wrote before the URLs had a language, for every visitor, a guess from the browser's languages included (GH-4669). It is no pick, so it is
 * read by nothing and the app expires it where it finds it.
 */
export const LEGACY_LANGUAGE_COOKIE = 'wd_lang'

/**
 * Whether a text is the code of a locale of the app, as `@nuxtjs/i18n` takes a cookie: exactly.
 *
 * @param value Any value, such as a cookie
 * @returns True for `de`, `en`, `de-hh` and the other codes of `LOCALES`
 */
export function isLocaleCode(value: unknown): value is LocaleCode {
  return typeof value === 'string' && LOCALES.some(locale => locale.code === value)
}

/** The locale of a code, which `isLocaleCode` has said is one. */
export function localeOf(code: LocaleCode): typeof LOCALES[number] {
  return LOCALES.find(locale => locale.code === code)!
}

/**
 * The language of a path, and the path without the prefix of that language.
 *
 * @param path A request path or a route's path, `/de/about` or `/about`; a query or fragment stays with the path
 * @returns The locale of the prefix (English where there is none) and the path as the pages are listed: `/de/about` is `de` and `/about`, `/de` is `de` and `/`.
 * A prefix is a whole first segment that names a locale (the router takes `/DE` for `/de`): `/deutsch` has none. English has no prefix: `/en/about` is no page, so it has none either.
 */
export function splitLocalePath(path: string): { locale: LocaleCode, path: string } {
  if (!path.startsWith('/'))
    return { locale: DEFAULT_LOCALE, path }
  // the first segment ends at the next `/`, `?` or `#`
  let end = 1
  while (end < path.length && !'/?#'.includes(path.charAt(end)))
    end += 1
  // the router takes `/DE/about` for `/de/about`
  const code = path.slice(1, end).toLowerCase()
  if (!isLocaleCode(code) || code === DEFAULT_LOCALE)
    return { locale: DEFAULT_LOCALE, path }
  const rest = path.slice(end)
  return { locale: code, path: rest === '' || !rest.startsWith('/') ? `/${rest}` : rest }
}

/**
 * Whether going from one address to another is to scroll (GH-4669): to the top or to the anchor, as for any other page. The same page in another language is not
 * another page, so a pick keeps the place the reader is at; a link to it with an anchor that the page has not got yet scrolls to it, and the anchor the page already
 * had (a chip of the methods page writes one) is where the reader was, not a place to go back to.
 *
 * @param next The address that is gone to
 * @param next.path Its path
 * @param next.hash Its anchor, `#id`, or an empty text
 * @param previous The address it is gone from
 * @param previous.path Its path
 * @param previous.hash Its anchor
 * @param previous.matched The pages of the router it matches: none for the first page, which has no page before it
 * @returns False where the reader keeps the place
 */
export function scrollsBetween(next: { path: string, hash: string }, previous: { path: string, hash: string, matched: readonly unknown[] }): boolean {
  return previous.matched.length === 0
    || splitLocalePath(next.path).path !== splitLocalePath(previous.path).path
    || (next.hash !== '' && next.hash !== previous.hash)
}

/**
 * The path of a page in a language.
 *
 * @param locale The code of a locale
 * @param path The path of the page without a prefix: `/about`, `/` for the home page
 * @returns `/de/about` for German, `/about` for English; the home page of the other languages is `/de`, with no slash. A query or fragment may follow the path.
 */
export function localizedPath(locale: LocaleCode, path: string): string {
  if (locale === DEFAULT_LOCALE)
    return path
  const bare = path.startsWith('/?') || path.startsWith('/#') ? path.slice(1) : path
  return path === '/' ? `/${locale}` : `/${locale}${bare}`
}

/**
 * The pages of the app that have no URL of each language: the documentation, which is English only (its text has no translation), and the widget, a
 * frame for other sites and no page to find. Their URLs have no prefix, in every language of the page around them (GH-4669).
 */
const UNLOCALIZED_PATHS: readonly RegExp[] = [/^\/docs(?:[/?#]|$)/i, /^\/widget(?:[/?#]|$)/i]

/**
 * Whether a path is of a page that has a URL for each language.
 *
 * @param path A path without a prefix of a language
 * @returns False for the documentation and the widget
 */
export function isLocalizedPath(path: string): boolean {
  return !UNLOCALIZED_PATHS.some(pattern => pattern.test(path))
}
