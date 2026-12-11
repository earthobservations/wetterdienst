// The language of a page's title (GH-4724, WCAG 3.1.2). `<html lang>` is the language of the chrome, which is the reader's pick, and the title of most
// pages is the catalogue's, so it is in that language too. A few pages are in a language of their own, and so is their title: the documentation is English, the
// privacy policy is German or English. A screen reader that is told a language reads the text in its voice, so the route announcer, which says the
// title after every navigation, is told the title's.

/** The path of a page of the documentation (`/docs`, `/docs/usage/python-api`): English whatever the language of the page around it */
const DOCS_PATH = /^\/docs(?:\/|$)/

/** The page of a provider (`/providers/dwd`, not the list at `/providers`): its title is the provider's English name (`pages/providers/[provider].vue`) */
const PROVIDER_PATH = /^\/providers\/[^/]+/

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
 * @returns `en` on a page of the documentation and of a provider, the policy's language on the privacy policy, else the locale's own tag
 */
export function titleLanguage(path: string, code: string, tag: string): string {
  if (DOCS_PATH.test(path) || PROVIDER_PATH.test(path))
    return 'en'
  if (PRIVACY_PATHS.includes(path.replace(/\/$/, '')))
    return privacyLanguage(code)
  return tag
}
