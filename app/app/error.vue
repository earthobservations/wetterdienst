<script setup lang="ts">
import type { NuxtError } from '#app'
// Nuxt's own error page, which is what the app showed before this file existed (and what a project without an
// `error.vue` gets); it is not a registered component, so it is imported. It draws every error but a 404.
import NuxtErrorPage from '#app/components/nuxt-error-page.vue'

// Drawn unless the page is framed by another origin outside the widget: then there is nothing to show
// (`app/utils/frame-guard.ts`), which is also why none of what it draws names the path that was asked for.
const props = defineProps<{ error: NuxtError }>()

const { t, localeProperties } = useI18n()
const localePath = useAppLocalePath()
const router = useRouter()

const blank = useFrameBlank()
// Nuxt's own 404 page injects an inline script for its back button, which the Content Security Policy
// (a nonce per response, no `'unsafe-inline'` for scripts) refuses, so the button never appeared. This one is
// drawn by Vue, in the language of the app, and has a link home that does not need a script.
const notFound = computed(() => props.error.statusCode === 404)

// A back button only where there is a page of the app to go back to, as in Nuxt's own page: the router's state names
// the previous page of an in-app `showError(404)` (an unknown path that the router is asked for is a full load in
// production, `serverPathFallback`), and a same-origin referrer the page a full load came from. Both need a history
// to go back in: a tab opened by a link (`target="_blank"`, a middle click) has the referrer and no earlier entry,
// and its button would do nothing.
const canGoBack = ref(false)
onMounted(() => {
  const fromApp = Boolean(window.history.state?.back) || document.referrer.startsWith(`${window.location.origin}/`)
  canGoBack.value = fromApp && window.history.length > 1
})

// What the announcer says: the title of this page, once the head holds it (GH-4742). `NuxtRouteAnnouncer` says the title of the document that its shared state last read,
// and while `app.vue` is replaced by this page it is still mounted and holds the title of the page that was left (`Glossar - Wetterdienst`), which the announcer of this page
// took over and showed under its own language until the head had rendered this page's title. So the announcer is drawn at once, empty (a live region that is there before its
// text is what a screen reader tells a change of; and the server's page, which has none, is the same as the browser's first one), and says nothing of its own: the text is given
// to it (the slot) once the page is mounted, when the old page is gone and the head has no change waiting, which is when `document.title` is the title of this page, together
// with the language it is read in (the two change as one); and again whenever the head has rendered another title (an error that follows another with a title of its own). A
// title that has been said is not said again, as for every page. Only a title that is this error's is said: the 404's own, or, for Nuxt's page, one of its format
// (`503 - Service problem | Nuxt`): until that page's code has loaded the head holds the title the document had before, which is not this page's to say.
const language = computed(() => notFound.value ? localeProperties.value.tag as string : 'en')
const announced = ref('')
const announcedLanguage = ref(language.value)
let said = ''
// An error that is cleared leaves this page mounted until the page of the app has been set up, and what the head renders then is that page's (`app.vue` has the announcer
// again). The region is emptied by the clear, so that the title of an error that follows is a change of it even if it is the one that was said before. (Nuxt tells the clear
// before it goes to the page it was asked to; the error is gone and the app is drawn when that is done, a redirect that a guard refuses by returning false included; one whose
// guard throws leaves the error shown and this page silent until the next error. The head entries of a page that is left go with it at once, as the app has no page
// transition, whose end Nuxt would wait for: `~transitionPromise`.)
let cleared = false
// (Nuxt's page reads its error once, so its status is the first one's where this page is given another: any status is its title, the format is what is looked for.)
const isOwnTitle = (title: string) => notFound.value ? title === `${t('notFound.title')} - Wetterdienst` : /^\d+ - .*\| Nuxt$/.test(title)
const nuxtApp = useNuxtApp()
const head = injectHead()
onMounted(() => {
  const say = () => {
    if (head.dirty || cleared)
      return
    const title = document.title.trim()
    if (!isOwnTitle(title))
      return
    const spoken = `${language.value}:${title}`
    if (spoken === said)
      return
    said = spoken
    announcedLanguage.value = language.value
    announced.value = title
  }
  const stop = head.hooks?.hook('dom:rendered', say)
  const stopCleared = nuxtApp.hook('app:error:cleared', () => {
    cleared = true
    said = ''
    announced.value = ''
  })
  // an error that comes after a clear is a new one
  // The hook runs before the error is given to this page (and Nuxt's own `app:error` hook of the head has run before it, so the title may be in the document already): the page
  // says the title when it has the new error, which is what is told then, in its language, not before.
  const stopError = nuxtApp.hook('app:error', () => {
    cleared = false
  })
  watch(() => props.error, say, { flush: 'post' })
  onScopeDispose(() => {
    stop?.()
    stopCleared()
    stopError()
  })
  // where the head has nothing waiting by now; usually it has (its render is a task of its own) and the hook above says the text, in a task after the region is in the page
  void nextTick(say)
})

// `app.vue` sets `<html lang>` and this page replaces it, so it is set here for every error that is drawn, not only the 404 (GH-4730, WCAG 3.1.1): the 404 is the app's own
// text, in the tag of the pick (`nds` for `de-hh`, which is Low German, not the app's code of the locale); every other error is Nuxt's page, whose text is English (its
// status text, its description, the message of the error), so it says so, and the title is its own.
useHead(() => blank.value
  ? {}
  : notFound.value
    ? { htmlAttrs: { lang: localeProperties.value.tag as string }, title: `${t('notFound.title')} - Wetterdienst` }
    : { htmlAttrs: { lang: 'en' } })
</script>

<template>
  <!-- `app.vue`'s announcer is not drawn while this page replaces it, so a navigation of the app to a page that is none (a 404) or an error that is shown (`showError`: a 500, a 503) is announced here
       (GH-4731, GH-4738, WCAG 4.1.3). It says the title of the page, in the language of that title: the 404's is the app's own text, in the pick's tag; the title of every other error is Nuxt's own,
       English (`<status> - <status text> | Nuxt`, set by its page), as the rest of that page. Beside the page, not in it, so that no element of the page has a `lang` of its own. -->
  <NuxtRouteAnnouncer v-if="!blank" :lang="announcedLanguage">
    {{ announced }}
  </NuxtRouteAnnouncer>
  <div v-if="blank" />
  <main v-else-if="notFound" class="min-h-screen grid place-content-center px-4 text-center">
    <div class="max-w-lg">
      <img src="/icon.svg" alt="" width="56" height="56" class="mx-auto mb-6 size-14">
      <p class="text-6xl font-extrabold tracking-tight tabular-nums mb-4">
        404
      </p>
      <h1 class="text-2xl font-semibold mb-2">
        {{ t('notFound.title') }}
      </h1>
      <p class="text-muted mb-6">
        {{ t('notFound.text') }}
      </p>
      <div class="flex flex-wrap items-center justify-center gap-3">
        <!-- a full load, not a navigation of the app: the page that is sent for the address of the home page has the script of the head that takes a reader who picked a language to it (GH-4669), which a 404 has not -->
        <UButton :to="localePath('/')" external icon="i-ph-house" :label="t('notFound.home')" />
        <UButton
          v-if="canGoBack"
          icon="i-ph-arrow-left"
          color="neutral"
          variant="outline"
          :label="t('notFound.back')"
          @click="router.back()"
        />
      </div>
    </div>
  </main>
  <NuxtErrorPage v-else :error="error" />
</template>
