import { pickLocale } from '#shared/utils/language'
import { DEFAULT_LOCALE, isLocaleCode, isLocalizedPath, LANGUAGE_COOKIE, localizedPath, splitLocalePath } from '#shared/utils/locales'

// A visitor who has picked a language is taken to it (GH-4669), in the browser and once the page is up: the page the server sent is the one the URL names,
// English for a URL with no prefix, whoever asked and whatever their browser says; a crawler is never moved, since none keeps a cookie and none picks a language.
// Only the remembered pick moves anyone: not `Accept-Language`, and not a language a page was merely opened in (the cookie is written by the picker alone,
// `composables/useLanguage.ts`). Only a URL with no prefix moves: one that names a language (`/fr/about`, a link someone shared) is shown in it.
//
// - A page that has a URL for each language goes to its URL in the language (`/about` to `/de/about`), replacing the one in the history, so that Back
//   does not return to a page that moves on again.
// - The documentation has one URL, in English, and the widget one, for other sites to frame: the language of the page around the documentation's text is
//   the pick, and the widget's is the pick or else the browser's, as it was before the URLs had a language. Neither changes its URL.
export default defineNuxtPlugin((nuxtApp) => {
  nuxtApp.hook('app:mounted', async () => {
    // read when the page is up: the cookie as the browser holds it now
    const cookie = await nuxtApp.runWithContext(() => useCookie<string | undefined>(LANGUAGE_COOKIE, { default: () => undefined }))
    const router = useRouter()
    const route = router.currentRoute.value
    const { locale: named, path } = splitLocalePath(route.path)
    // a URL that names a language is in it; and an address that is no page has nothing to show in another one
    if (named !== DEFAULT_LOCALE || route.matched.length === 0)
      return
    const i18n = nuxtApp.$i18n
    const widget = /^\/widget(?:\/|$)/.test(path)
    const wanted = widget ? pickLocale(cookie.value, navigator.languages) : cookie.value
    if (!isLocaleCode(wanted) || wanted === i18n.locale.value)
      return
    if (isLocalizedPath(path))
      await navigateTo(localizedPath(wanted, route.fullPath), { replace: true })
    else
      await i18n.setLocale(wanted)
  })
})
