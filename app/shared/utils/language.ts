// The language of a page whose URL names none (GH-4106, GH-4669). The pages that have a URL for each language are in the language of the URL, never
// in one the browser asks for: a crawler and a visitor who follow the same link read the same page. The widget, which is drawn by the browser
// alone and is no page to find, has no prefix and no chrome of the visitor's own: it is in the remembered choice (the `wd_lang_pick` cookie), else in the
// browser's language (English, not German, for a language the app has none of).
import type { LocaleCode } from './locales'
// `#i18n-kit/browser` is `@internal` in @nuxtjs/i18n. Reusing the module's own matcher is what keeps the widget matching a browser's language as the app did
// before the URLs had a language; a minor release of the module may move it, which the build and `pnpm typecheck` would catch (and `tests/unit/language.test.ts` would then fail).
import { findBrowserLocale } from '#i18n-kit/browser'
import { DEFAULT_LOCALE, isLocaleCode, LOCALES } from './locales'

/**
 * The language of a page that has no prefix and none of its own: the remembered choice, else the first of the browser's languages that a locale
 * matches, else English.
 *
 * @param cookie The `wd_lang_pick` cookie, if any; a value that is no locale of the app is ignored
 * @param languages The languages of the browser, the preferred first (`navigator.languages`)
 * @returns The code of a locale of the app
 */
export function pickLocale(cookie: string | undefined, languages: readonly string[]): LocaleCode {
  if (isLocaleCode(cookie))
    return cookie
  const found = findBrowserLocale(LOCALES.map(({ code, language }) => ({ code, language })), languages)
  return isLocaleCode(found) ? found : DEFAULT_LOCALE
}
