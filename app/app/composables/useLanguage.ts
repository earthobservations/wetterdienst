import { isLocaleCode, LANGUAGE_COOKIE } from '#shared/utils/locales'

/**
 * The language the visitor picked, which the app remembers (GH-4669). Only a pick is remembered: a page opened in some language by its URL, a shared link's,
 * leaves the choice as it was. The cookie is `wd_lang` as it was when the module wrote it for every language a page was shown in; a year, for this site's pages.
 *
 * @returns The remembered code (undefined if none, or one that names no language of the app), and `pick`, which remembers a language and shows the current page in it
 */
export function useLanguage() {
  const cookie = useCookie<string | undefined>(LANGUAGE_COOKIE, { path: '/', maxAge: 60 * 60 * 24 * 365, sameSite: 'lax', default: () => undefined })
  const { locale, setLocale } = useI18n()

  /**
   * Remembers a language and moves to the current page in it: another URL for a page that has one for each language (`/about` and `/de/about`), the same one for
   * the documentation, which is English and has the chrome around it in the language only.
   *
   * @param code The code of a locale of the app
   */
  async function pick(code: string) {
    if (!isLocaleCode(code))
      return
    cookie.value = code
    // the page is the same page in another language: where the reader was on it stays (the router scrolls to the top for another path)
    const scrolled = window.scrollY
    await setLocale(code)
    await nextTick()
    if (window.scrollY !== scrolled)
      window.scrollTo({ top: scrolled, behavior: 'instant' })
  }

  return {
    remembered: computed(() => isLocaleCode(cookie.value) ? cookie.value : undefined),
    locale,
    pick,
  }
}
