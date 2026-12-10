import { pickLocale } from '#shared/utils/language'
import { DEFAULT_LOCALE, isLocaleCode, isLocalizedPath, LANGUAGE_COOKIE, LEGACY_LANGUAGE_COOKIE, localizedPath, splitLocalePath } from '#shared/utils/locales'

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
  // The cookie of the module's detection (`wd_lang`) held a guess for every visitor and is no pick: it is not read, and it is expired where it is found
  if (document.cookie.split('; ').some(entry => entry.startsWith(`${LEGACY_LANGUAGE_COOKIE}=`)))
    document.cookie = `${LEGACY_LANGUAGE_COOKIE}=; path=/; max-age=0; samesite=lax`
  // The widget is drawn by the browser alone and has its language before its first render, as it had before the URLs had a language: the language the module chooses
  // for the first render (`i18n:beforeLocaleSwitch`) is made the pick or, failing it, the browser's language.
  if (/^\/widget(?:\/|$)/i.test(window.location.pathname)) {
    const cookie = useCookie<string | undefined>(LANGUAGE_COOKIE, { default: () => undefined })
    nuxtApp.hook('i18n:beforeLocaleSwitch', (data) => {
      if (data.initialSetup)
        data.newLocale = pickLocale(cookie.value, navigator.languages)
    })
  }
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
    const widget = /^\/widget(?:\/|$)/i.test(path)
    const wanted = widget ? pickLocale(cookie.value, navigator.languages) : cookie.value
    if (!isLocaleCode(wanted) || wanted === i18n.locale.value)
      return
    if (isLocalizedPath(path)) {
      // A tool puts its state into the query of the address once it is up (`router.replace({ query })`, which keeps the path it finds), and one that does so while this
      // navigation is under way (the messages of the language are still being loaded) supersedes it: so the move is made again where the page is not in the language yet.
      for (let attempt = 0; attempt < 3 && splitLocalePath(router.currentRoute.value.path).locale !== wanted; attempt++)
        await navigateTo(localizedPath(wanted, router.currentRoute.value.fullPath), { replace: true })
    }
    else {
      await i18n.setLocale(wanted)
    }
  })
})
