import type { Ref } from 'vue'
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
    // read when the page is up: the cookie as the browser holds it now (not before the first `await`: the header's row of tabs is told it is to wait in this tick)
    const cookie = { value: document.cookie.split('; ').find(entry => entry.startsWith(`${LANGUAGE_COOKIE}=`))?.slice(LANGUAGE_COOKIE.length + 1) }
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
    // while the page is on its way to the language, the header's row of tabs is not shown: it would be measured in the language it leaves and change with the move
    const moving = nuxtApp.runWithContext(() => useState('language-moving', () => false)) as Ref<boolean>
    moving.value = true
    const moves = nuxtApp.runWithContext(() => useState('language-moves', () => 0)) as Ref<number>
    if (isLocalizedPath(path)) {
      // A tool puts its state into the query of the address once it is up (`router.replace({ query })`, which keeps the path it finds, still the one with no prefix while this
      // navigation is under way: the messages of the language are being loaded), and that navigation supersedes this one, and sets the language back. So until the page is in
      // the language, a navigation to a page with no prefix is made to the page in the language (query and anchor kept), whoever makes it. It is not for long: the guard is
      // gone when the page has arrived, or after ten seconds, and it is for the pages that have a URL for each language only.
      // (only the navigations of a page to itself, which is what a tool makes, and only while the pick is still the one asked for: the picker writes the cookie first)
      const stillAsked = () => document.cookie.split('; ').includes(`${LANGUAGE_COOKIE}=${wanted}`)
      const bare = (at: string) => splitLocalePath(at).path
      // the reader went to another page while the language was being loaded (a click on a link): they are where they went, and the move is not made
      let left = false
      let released = false
      const stop = router.beforeEach((to, from) => {
        if (bare(to.path) !== bare(from.path))
          left = true
        const target = splitLocalePath(to.path)
        if (stillAsked() && target.locale === DEFAULT_LOCALE && to.matched.length > 0 && isLocalizedPath(target.path) && to.path === from.path)
          return { path: localizedPath(wanted, to.path), query: to.query, hash: to.hash, replace: true }
      })
      // The middleware of a navigation that was superseded goes on loading the messages and then sets the language: on a page with no prefix that is German. While the move
      // may still be under way, a language set that the page the reader is on does not have is put back to the page's.
      const unhook = nuxtApp.hook('i18n:localeSwitched', ({ newLocale }) => {
        const shown = splitLocalePath(router.currentRoute.value.path).locale
        if (left && !released && newLocale === wanted && shown !== wanted)
          i18n.locale.value = shown as typeof i18n.locale.value
      })
      // (a navigation that failed, or was superseded, is not an arrival)
      const done = router.afterEach((to, _from, failure) => {
        if (failure)
          return
        stop()
        if (splitLocalePath(to.path).locale === wanted) {
          // the page has arrived in the language: it is made anew (what it fetched while it was English is fetched again), and the header's row is shown when it is there
          moves.value++
          nuxtApp.hooks.hookOnce('page:finish', () => {
            moving.value = false
          })
          release()
        }
        else {
          // another page: the header is shown as it is, and the language is kept as the page's own until the move can no longer come
          moving.value = false
          const shown = splitLocalePath(to.path).locale
          if (i18n.locale.value !== shown)
            i18n.locale.value = shown as typeof i18n.locale.value
        }
      })
      // the header's row of tabs is shown again after ten seconds whatever happens; the guard stays for a minute, for a move that is slow
      const shownAgain = setTimeout(() => {
        moving.value = false
      }, 10_000)
      const gone = setTimeout(release, 60_000)
      function release() {
        released = true
        clearTimeout(gone)
        clearTimeout(shownAgain)
        stop()
        done()
        unhook()
      }
      try {
        // The messages first, so that the navigation to the language's page has little left to wait for
        await i18n.loadLocaleMessages(wanted)
        if (!released && !left && router.currentRoute.value.fullPath === route.fullPath && stillAsked()) {
          await navigateTo(localizedPath(wanted, route.fullPath), { replace: true })
        }
        else {
          moving.value = false
          if (left === false)
            release()
        }
      }
      catch (error) {
        // the page stays as it is, in English, and the app goes on
        console.error('the page could not be moved to the language the reader picked', error)
        moving.value = false
        release()
      }
    }
    else {
      try {
        await i18n.setLocale(wanted)
      }
      catch (error) {
        console.error('the page could not be shown in the language the reader picked', error)
      }
      finally {
        moving.value = false
      }
    }
  })
})
