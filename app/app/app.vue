<script setup lang="ts">
import { JSON_LD_SELECTOR } from '#shared/utils/json-ld'
import { splitLocalePath } from '#shared/utils/locales'
import { alternateLinks, canonicalUrl, findSeoRoute, HOME_TITLE_KEY, isNotIndexed, normalizePath, notIndexedTitleKey, OG_IMAGE, OG_IMAGE_ALT_KEY, siteOrigin } from '#shared/utils/seo'
import { announcedTitleLanguage } from '#shared/utils/title-language'
import { TOAST_VIEWPORT_CLASS } from '~/composables/useToastInset'

const { t, locale, localeProperties } = useI18n()
const route = useRoute()
// the page without the prefix of its language, which the list of the pages is written in (GH-4669)
const pagePath = usePagePath()
// the page's key: its path without the prefix of its language, so that a page in another language is patched, not made anew (one function: the key is watched by identity)
const pageKey = (page: { path: string }) => splitLocalePath(page.path).path

// a toast over the footer must not hide the link the focus is on (GH-3575)
useToastInset()
// on a phone the bars hide while the page is scrolled down and come back when it is scrolled up (GH-4226)
useBarsHideOnScroll()

// What a search engine and a link preview are told about the page (GH-3497). The server writes the same tags into the
// HTML it sends, in the language of the address, for a crawler that runs no script (`server/plugins/seo-head.ts`, which
// leaves these out of the server's render); in the browser these keep them to the page that is shown. The pages are listed in `shared/utils/seo.ts`; a path that is not one (a 404) is told as the site,
// with no canonical link of its own. The page of a provider tells itself (`app/pages/providers/[provider].vue`).
const config = useRuntimeConfig()
const seoRoute = computed(() => findSeoRoute(pagePath.value))
const homeTitle = computed(() => t(HOME_TITLE_KEY))
// a page out of the index is named as the server names it (GH-4777), not as the site
const ownTitleKey = computed(() => seoRoute.value ? undefined : notIndexedTitleKey(pagePath.value))
const seoTitle = computed(() => seoRoute.value && seoRoute.value.title !== HOME_TITLE_KEY
  ? `${t(seoRoute.value.title)} - Wetterdienst`
  : (ownTitleKey.value ? `${t(ownTitleKey.value)} - Wetterdienst` : homeTitle.value))
const seoDescription = computed(() => t(seoRoute.value?.description ?? 'seo.description'))
// each language's page is its own canonical, and names the page's other languages (the same tags the server writes, `server/utils/seoHead.ts`)
const canonical = computed(() => seoRoute.value ? canonicalUrl(config.public.siteUrl, seoRoute.value.path, locale.value) : undefined)
const alternates = computed(() => seoRoute.value ? alternateLinks(config.public.siteUrl, seoRoute.value.path) : [])
// the image of a link preview: 1200 x 630 px (`public/og-image.png`, `scripts/gen-og-image.mjs`, GH-4667)
const imageUrl = computed(() => `${siteOrigin(config.public.siteUrl)}${OG_IMAGE.path}`)
const imageAlt = computed(() => t(OG_IMAGE_ALT_KEY))

// The route announcer says the page's title after a navigation, so it is told the title's language, which is not the page's where the page has a language of its own
// (the documentation's title is English). It sets the `lang` of the live region it draws (the attribute is the announcer's root's, and the region is inside it).
// The path is the router's own, which is the new page's the moment the navigation is confirmed: `useRoute()` here is the app's route, which follows only when the
// new page has been resolved, after the announcer has taken the new title (so it would be read in the language of the page before)
const router = useRouter()
// A page whose title is in a language its path does not tell says it (the provider's English name, `useOwnTitleLanguage`, GH-4729)
const titleLanguageClaim = useTitleLanguageClaim()
const announcedLanguage = computed(() => announcedTitleLanguage(router.currentRoute.value.path, titleLanguageClaim.value, locale.value, localeProperties.value.tag as string))

// Keep <html lang> in sync with the active locale: the language tag of its text (`nds` for `de-hh`, which is Low German)
useHead({
  htmlAttrs: { lang: () => localeProperties.value.tag as string },
  // the title of a page that sets none: the home page's, and the one a page has until its own is set
  // a page names itself (`useHead({ title })`), and the document says whose page it is; the home page,
  // which names nothing, is the sentence that says what the site is
  titleTemplate: title => title && title !== homeTitle.value ? `${title} - Wetterdienst` : homeTitle.value,
})
// no link at all where the path is no page of the index: an empty `href` would name the page itself
useHead(() => ({
  link: [
    ...(canonical.value ? [{ rel: 'canonical' as const, href: canonical.value }] : []),
    ...alternates.value.map(link => ({ rel: 'alternate' as const, hreflang: link.hreflang, href: link.href })),
  ],
}))
useSeoMeta({
  description: seoDescription,
  robots: () => isNotIndexed(pagePath.value) ? 'noindex' : undefined,
  ogType: 'website',
  ogSiteName: 'Wetterdienst',
  ogTitle: seoTitle,
  ogDescription: seoDescription,
  ogUrl: canonical,
  // the language and territory of the locale, written the way Open Graph wants it (`de_DE`)
  ogLocale: () => localeProperties.value.ogLocale as string | undefined,
  ogImage: imageUrl,
  ogImageType: 'image/png',
  ogImageWidth: OG_IMAGE.width,
  ogImageHeight: OG_IMAGE.height,
  ogImageAlt: imageAlt,
  twitterCard: 'summary_large_image',
  twitterTitle: seoTitle,
  twitterDescription: seoDescription,
  twitterImage: imageUrl,
  twitterImageAlt: imageAlt,
})

// The structured data (JSON-LD) is the shell's alone (GH-4667): the server writes it for the path that was asked for, from the builders of
// `shared/utils/json-ld.ts`, and a crawler reads it there (it follows no link of the page it renders). The script does not write it again, but it
// does not leave the data of one page on another: the block names the path it describes, and goes when the visitor moves on, as the canonical
// link and the tags above are replaced.
watch(() => route.path, (path) => {
  for (const block of document.querySelectorAll<HTMLElement>(JSON_LD_SELECTOR)) {
    if (block.dataset.path !== normalizePath(path))
      block.remove()
  }
})

// UApp is given no `locale`: Nuxt UI's `ui-i18n` plugin follows the @nuxtjs/i18n locale and gives its components'
// own strings (pager, toaster, number field) in the page's language (GH-3955; tests/nuxt/components/ui-locale.test.ts)

// framed by another origin anywhere but the widget: nothing is drawn (app/utils/frame-guard.ts)
const blank = useFrameBlank()
const isWidget = computed(() => isWidgetPath(route.path))
// the documentation has a header of its own (GH-5029)
const isDocs = computed(() => /^\/docs(?:\/|$)/.test(route.path))
// Leaving the documentation takes its header away, with what had the focus or would get it back (a link, the search's button, the settings'):
// where the focus is then on nothing, it goes to the page's `main`, as the skip link's does (WCAG 2.4.3). After the dialog or popover that
// was left has given the focus back, which it does a moment later
watch(isDocs, (docs) => {
  if (docs || !import.meta.client)
    return
  // the document of now: a test's may be gone when the timer fires
  const page = document
  setTimeout(() => {
    if (!page.activeElement || page.activeElement === page.body)
      page.getElementById('content')?.focus({ preventScroll: true })
  }, 100)
})
</script>

<template>
  <div v-if="blank" />
  <UApp v-else :toaster="{ ui: { viewport: TOAST_VIEWPORT_CLASS } }">
    <!-- tells a screen reader which page the client-side navigation has arrived on (WCAG 4.1.3) -->
    <NuxtRouteAnnouncer :lang="announcedLanguage" />
    <!-- The shell (GH-3518): the header, the tab bar of the narrow layout, the page and the footer, all in the one
         frame of main.css. The widget is a page of its own, with a bar of its own and none of these. -->
    <template v-if="!isWidget">
      <!-- past the header and the tab bar, to the page (WCAG 2.4.1) -->
      <a href="#content" class="skip-link">{{ t('shell.skipToContent') }}</a>
      <DocsHeader v-if="isDocs" />
      <AppHeader v-else />
      <AppTabBar />
      <!-- the target of the skip link takes the focus, so the next Tab is the page's first control -->
      <main id="content" class="app-main" tabindex="-1">
        <!-- the connection is gone (GH-4866): said once, for every page -->
        <OfflineNotice />
        <!-- a page names a layout it is shown in (`definePageMeta({ layout })`): the documentation's keeps its sidebar from page to page (GH-4653); the others have none -->
        <NuxtLayout>
          <!-- keyed by the page without the prefix of its language: the same page in another language is patched, not made anew, so that a pick in the menu keeps the tool's state, the focus and the scroll (GH-4669) -->
          <NuxtPage :page-key="pageKey" />
        </NuxtLayout>
      </main>
      <AppFooter />
    </template>
    <NuxtPage v-else :page-key="pageKey" />
  </UApp>
</template>
