import { isLocaleCode, isLocalizedPath, LANGUAGE_COOKIE, localizedPath, splitLocalePath } from '#shared/utils/locales'

/**
 * The language the visitor picked, which the app remembers (GH-4669). Only a pick is remembered: a page opened in some language by its URL, a shared link's,
 * leaves the choice as it was. The cookie is `wd_lang_pick`, written by the picker alone (the module's `wd_lang` was a guess for every visitor, and is no pick); a year, for this site's pages.
 *
 * @returns The remembered code (undefined if none, or one that names no language of the app), and `pick`, which remembers a language and shows the current page in it
 */
export function useLanguage() {
  const cookie = useCookie<string | undefined>(LANGUAGE_COOKIE, { path: '/', maxAge: 60 * 60 * 24 * 365, sameSite: 'lax', default: () => undefined })
  const { locale, setLocale } = useI18n()
  const router = useRouter()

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
    // (the router's current route: `useRoute()` outside of setup is the one of the page that has finished, not of a navigation that is under way)
    const bare = splitLocalePath(router.currentRoute.value.fullPath)
    try {
      if (isLocalizedPath(bare.path)) {
        // the page in the language replaces the page in the history, as the move of a remembered language does: Back leaves the page and does not flip its language
        // (the same page in another language is not scrolled to the top: `middleware/same-page-scroll.global.ts`)
        await navigateTo(localizedPath(code, bare.path), { replace: true })
      }
      else {
        await setLocale(code)
      }
    }
    catch (error) {
      // the callers do not wait for it: the page stays in the language it was in, and the pick is remembered for the next visit
      console.error('the page could not be shown in the language the reader picked', error)
    }
  }

  return {
    locale,
    pick,
  }
}
