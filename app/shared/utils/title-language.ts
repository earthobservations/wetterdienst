// The language of a page's title (GH-4724, WCAG 3.1.2). `<html lang>` is the language of the chrome, which is the reader's pick, and the title of most
// pages is the catalogue's, so it is in that language too. A few pages are in a language of their own, and so is their title: the documentation is English, the
// privacy policy is German or English. A screen reader that is told a language reads the text in its voice, so the route announcer, which says the
// title after every navigation, is told the title's.

import { splitLocalePath } from './locales'

/** The path of a page of the documentation (`/docs`, `/docs/usage/python-api`): English whatever the language of the page around it */
const DOCS_PATH = /^\/docs(?:\/|$)/

/** The privacy policy, at `/datenschutz` and its alias `/privacy` */
const PRIVACY_PATHS = ['/datenschutz', '/privacy']

/**
 * The language the privacy policy is written in for a locale: German for the German locales (the binding text, `de` and the Low German of `de-hh`), English for
 * every other language (`pages/datenschutz.vue`).
 *
 * @param code The code of the locale (`de`, `de-hh`, `fr`)
 * @returns `de` or `en`
 */
export function privacyLanguage(code: string): 'de' | 'en' {
  return code === 'de' || code === 'de-hh' ? 'de' : 'en'
}

/**
 * The language tag of a page's title.
 *
 * @param path The path of the page without the prefix of its language (`usePagePath`)
 * @param code The code of the locale of the page around it
 * @param tag The language tag of that locale (`localeProperties.tag`: `nds` for `de-hh`)
 * @returns `en` on a page of the documentation, the policy's language on the privacy policy, else the locale's own tag
 */
export function titleLanguage(path: string, code: string, tag: string): string {
  // the router matches a path whatever its case (`/Privacy`, `/Docs/usage`), as `splitLocalePath` and the list of pages do
  const lower = path.toLowerCase()
  if (DOCS_PATH.test(lower))
    return 'en'
  if (PRIVACY_PATHS.includes(lower.replace(/\/$/, '')))
    return privacyLanguage(code)
  return tag
}

/** A page's say of the language of its own title, where its path does not tell it (`useOwnTitleLanguage`): the title of a provider's page is the provider's English name */
export interface TitleLanguageClaim {
  /** The path of the page that says it (the router's, with the prefix of its language): a claim is only the page's own, so one that is left behind by a page that has gone says nothing */
  path: string
  language: string
}

/**
 * The language the route announcer reads the title of the page at a path in: the page's own where it says it, else what the path tells.
 *
 * @param fullPath The router's path of the page, with the prefix of its language (`/de/providers/dwd`)
 * @param claim What the page at some path has said of its title's language, or nothing
 * @param code The code of the locale of the page around it
 * @param tag The language tag of that locale
 * @returns The claim's language where it is the claim of this path, else `titleLanguage` of the path without its prefix
 */
export function announcedTitleLanguage(fullPath: string, claim: TitleLanguageClaim | null | undefined, code: string, tag: string): string {
  if (claim && claim.path === fullPath)
    return claim.language
  return titleLanguage(splitLocalePath(fullPath).path, code, tag)
}
