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
// text is what a screen reader tells a change of), and says nothing of its own: the text is given to it (the slot) once the page is mounted, when the old page is gone and the head
// has no change waiting, which is when `document.title` is the title of this page; and again whenever the head has rendered another title (an error that follows another with a
// title of its own; the same title is not said again, as for every page). The head renders on every push, so it is a head that has been paused (a navigation of the app that has
// not finished) that has a change waiting, and the render that ends the wait is the hook.
// A page that is loaded (the server's, taken over by the browser) has its title in the head from the start, and a screen reader reads that title as the page is opened, so the
// region holds it from the start and says nothing more: it is no change of the page to announce.
const announced = ref(import.meta.client && useNuxtApp().isHydrating ? document.title.trim() : '')
const head = injectHead()
onMounted(() => {
  const say = () => {
    if (!head.dirty)
      announced.value = document.title.trim()
  }
  const stop = head.hooks?.hook('dom:rendered', say)
  onScopeDispose(() => stop?.())
  // after the render that has put the empty region into the page, so that its text is a change of it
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
  <NuxtRouteAnnouncer v-if="!blank" :lang="notFound ? (localeProperties.tag as string) : 'en'">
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
