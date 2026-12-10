import { pickLocale } from '#shared/utils/language'
import { isLocaleCode, isLocalizedPath, LANGUAGE_COOKIE, LEGACY_LANGUAGE_COOKIE, splitLocalePath } from '#shared/utils/locales'

// What the app does with the language a visitor picked (GH-4669), apart from the picker itself (`composables/useLanguage.ts`):
//
// - The page of an address with no prefix is taken to the language of the pick before the app starts, by a script of the head that the server sends with it
//   (`shared/utils/language-move.ts`): the app is never drawn in the wrong language first, and nothing here moves a page that has been shown.
// - The documentation, which is English and has one URL, has the page around its text in the language of the pick; the widget, which is drawn by the browser alone,
//   has the pick or else the browser's language, before its first render.
// - The cookie the module wrote before the URLs had a language (`wd_lang`) held a guess for every visitor and is no pick: nothing reads it, and it is expired where it is found.
export default defineNuxtPlugin((nuxtApp) => {
  if (document.cookie.split('; ').some(entry => entry.startsWith(`${LEGACY_LANGUAGE_COOKIE}=`)))
    document.cookie = `${LEGACY_LANGUAGE_COOKIE}=; path=/; max-age=0; samesite=lax`

  const picked = () => document.cookie.split('; ').find(entry => entry.startsWith(`${LANGUAGE_COOKIE}=`))?.slice(LANGUAGE_COOKIE.length + 1)

  // The widget has its language before its first render: the language the module chooses for the first render (`i18n:beforeLocaleSwitch`) is made the pick or, failing it,
  // the browser's language.
  if (/^\/widget(?:\/|$)/i.test(window.location.pathname)) {
    nuxtApp.hook('i18n:beforeLocaleSwitch', (data) => {
      if (data.initialSetup)
        data.newLocale = pickLocale(picked(), navigator.languages)
    })
  }

  // The documentation: the page around its text follows the pick once the page is the browser's (its text is English whatever the page around it says).
  nuxtApp.hook('app:mounted', async () => {
    const route = useRouter().currentRoute.value
    const { path } = splitLocalePath(route.path)
    const wanted = picked()
    // an address that is no page (a prefixed `/de/docs/x`, which has no twin) has no route: it would be shown in the pick's language, not its address's
    if (route.matched.length === 0 || isLocalizedPath(path) || /^\/widget(?:\/|$)/i.test(path) || !isLocaleCode(wanted) || wanted === nuxtApp.$i18n.locale.value)
      return
    try {
      await nuxtApp.$i18n.setLocale(wanted)
    }
    catch (error) {
      console.error('the page could not be shown in the language the reader picked', error)
    }
  })
})
