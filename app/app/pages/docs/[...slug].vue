<script setup lang="ts">
import type { ContentSurroundLink } from '@nuxt/ui'
import { canonicalUrl } from '#shared/utils/seo'

// A page of the documentation (GH-3419): a file of `../docs`, converted by `modules/docs` and rendered by Nuxt Content. The navigation is
// the toctrees of `docs/` (`/docs-navigation.json`: the captions of the root's toctrees are its groups), the table of contents the page's
// own headings, and every page is also `<path>.md`. The routes are the paths of the files.
const route = useRoute()
const path = computed(() => route.path.replace(/\/$/, '') || '/docs')

// Swagger UI (`/docs/rest-api/reference`) is a route of the server, not a page of this app: where the router meets its address (a
// client-side navigation to it) the page is loaded the ordinary way. The home page links to it; the navigation does not list it.
const isServerRoute = computed(() => SERVER_ROUTES.includes(path.value))
if (isServerRoute.value)
  await navigateTo(path.value, { external: true })
// an old link to an operation of Swagger UI, which was at `/docs` (`/docs#/default/values_api_values_get`), is the reference's, with its hash
const deepLink = swaggerDeepLink(path.value, route.hash)
if (deepLink)
  await navigateTo(deepLink, { external: true })

// a page that was divided among others (`/docs/usage/app`, GH-4672), and an anchor of it that the page the server sent it to does not have, is led
// on to the page that has the heading: the server never sees an anchor, so the browser arrives with it at the overview (`shared/utils/docs-moved.ts`)
const moved = docsMovedAddress(path.value, route.hash)
if (moved)
  await navigateTo(moved, { replace: true })

const { data: page } = await useAsyncData(() => `docs:${path.value}`, () => isServerRoute.value || moved ? Promise.resolve(null) : queryCollection('docs').path(path.value).first(), { watch: [path] })
if (!page.value && !isServerRoute.value && !moved)
  throw createError({ statusCode: 404, statusMessage: 'Page not found', fatal: true })

// the file is asked for with the build's id, so that a deploy that changes the toctrees is not served the sidebar of the one before from the
// browser's cache (the server keeps its hour); a file that is not a list (the app's shell, which answers a missing file with a 200) is no sidebar
const { app: { buildId } } = useRuntimeConfig()
const { data: groups } = await useAsyncData('docs:navigation', () => $fetch<unknown>(`${DOCS_NAVIGATION_URL}?v=${encodeURIComponent(buildId)}`, { responseType: 'json' }), { transform: asNavigation, default: () => [] })

// only the group of the current page, and the pages on the way to it, are open; the rest are closed until the reader opens them. A page is
// a new instance with every address (the sidebar is made anew), so what the reader opened by hand does not outlast the page
const blocks = computed(() => navigationBlocks(groups.value, path.value))

// the previous and next page are those of the walk of the toctrees, with the description of each from the page. The key is the page's own:
// a page is a new instance with every address, and a fixed key would hand it the entry of the page before (its "Next" would be itself)
const around = computed(() => neighbours(groups.value, path.value))
const { data: surround } = await useAsyncData(() => `docs:surround:${path.value}`, async () => {
  const [before, after] = around.value
  const paths = [before?.path, after?.path].filter((value): value is string => !!value)
  const described = paths.length ? await queryCollection('docs').where('path', 'IN', paths).select('path', 'description').all() : []
  const link = (page: { title: string, path: string } | null) => page ? { ...page, description: described.find(row => row.path === page.path)?.description } : undefined
  return [link(before), link(after)] as ContentSurroundLink[]
})

// the current page is in view in the sidebar, which on a deep page (a resolution of a provider's network) is longer than the window. Only
// the sidebar is scrolled: `scrollIntoView` would scroll the window as well, which it is not asked to
// (the groups that are open are drawn a frame or two after the page, and open with an animation of 200 ms, so the link is looked for for
// a few frames and put in view again when the groups have settled)
function placeCurrentLink(): boolean {
  const link = document.querySelector('aside [aria-current="page"]')
  const aside = link?.closest('aside')
  if (!link || !aside)
    return false
  // the part of the sidebar the reader sees: the sidebar's box can reach below the window's edge (it is laid out below the header, with room)
  const inner = aside.getBoundingClientRect()
  const top = Math.max(inner.top, 0)
  const bottom = Math.min(inner.bottom, window.innerHeight) - 24
  const at = link.getBoundingClientRect()
  if (at.top < top)
    aside.scrollTop -= top - at.top
  else if (at.bottom > bottom)
    aside.scrollTop += at.bottom - bottom
  return true
}
function showCurrentLink(frames = 30) {
  if (placeCurrentLink())
    setTimeout(placeCurrentLink, 400)
  else if (frames > 0)
    requestAnimationFrame(() => showCurrentLink(frames - 1))
}
onMounted(() => showCurrentLink())

// a page of a network (`/docs/data/provider/dwd/observation`) opens the explorer on it, where the app has that provider and network
// (the providers are asked for on those pages only: no other page of the documentation needs them, and none needs the backend)
const { data: providers, execute: askProviders } = useProviders({ immediate: false })
watch(path, (current) => {
  if (isNetworkPage(current) && !providers.value)
    void askProviders()
}, { immediate: true })
const explorerUrl = computed(() => explorerForDocsPath(path.value, providers.value?.providers))

/** The headings of the page, to the depth its front matter asks for (the TOC of a reference of hundreds of entries lists its sections) */
interface TocLink { id: string, depth: number, text: string, children?: TocLink[] }
function cut(links: TocLink[], depth: number): TocLink[] {
  return links.filter(link => link.depth <= depth).map(link => ({ ...link, children: link.children ? cut(link.children, depth) : undefined }))
}
const links = computed(() => cut((page.value?.body.toc?.links ?? []) as TocLink[], page.value?.tocDepth ?? 3))
const markdownUrl = computed(() => path.value === '/docs' ? '/docs.md' : `${path.value}.md`)
const editUrl = computed(() => `https://github.com/earthobservations/wetterdienst/edit/main/${page.value?.source}`)
// the page's title is a heading its links to `#<title>` name (Sphinx's was): the header has its id
const titleId = computed(() => page.value?.titleId)

// a link out there names the id Sphinx gave a heading (`#migrating-from-0-139-0`, `#term-wind_speed`), which the page does not have: the
// reader is taken to the heading the page's `aliases` name for it, as to any anchor (the router does not scroll on a first load)
useRevealHash({ auto: true, fallback: id => page.value?.aliases?.[id] })

// what the server's shell says of the page (`server/utils/seoHead.ts`, from the build's list of pages, GH-4667), which the script says again: the title
// that is told from the other pages' (`hourly` is the title of 25 of them), its description, and a canonical link and `og:url` of its own, the page's
// path with no query, no fragment and no `.html`
const config = useRuntimeConfig()
const seoTitle = computed(() => page.value?.seoTitle ?? page.value?.title ?? 'Documentation')
const seoDescription = computed(() => page.value?.seoDescription ?? page.value?.description)
const canonical = computed(() => page.value ? canonicalUrl(config.public.siteUrl, path.value) : undefined)
useHead(() => ({
  title: seoTitle.value,
  link: canonical.value ? [{ rel: 'canonical', href: canonical.value }] : [],
}))
useSeoMeta({
  description: seoDescription,
  ogTitle: () => `${seoTitle.value} - Wetterdienst`,
  ogDescription: seoDescription,
  ogUrl: canonical,
  twitterTitle: () => `${seoTitle.value} - Wetterdienst`,
  twitterDescription: seoDescription,
})

// the documentation is English (it has no catalogue of its own), so the words are here, not in `t()`
const WORDS = { copy: 'Copy page', copied: 'Copied', markdown: 'Markdown', edit: 'Edit on GitHub', menu: 'Documentation menu', toc: 'On this page', explorer: 'Open in explorer', reference: 'REST API reference' }

const toast = useToast()
const copied = ref(false)
/** The page as Markdown, to paste into a chat or an editor */
async function copyMarkdown() {
  try {
    const text = await $fetch<string>(markdownUrl.value, { responseType: 'text' })
    await navigator.clipboard.writeText(text)
    copied.value = true
    setTimeout(() => (copied.value = false), 2000)
  }
  catch {
    toast.add({ title: 'The page could not be copied', color: 'error' })
  }
}
</script>

<template>
  <div v-if="page" class="frame py-8">
    <UPage>
      <template #left>
        <UPageAside>
          <DocsSidebar :blocks="blocks" />
        </UPageAside>
      </template>

      <!-- no description under the title: it is the first paragraph of the page, which the page repeats; it is for the meta tag and llms.txt -->
      <UPageHeader :id="titleId" :title="page.title" :ui="{ root: 'pb-6' }">
        <template #links>
          <!-- Swagger UI is a page of the server, so a link that leaves the router (`external`) -->
          <UButton
            v-if="path === '/docs'"
            color="primary"
            variant="subtle"
            size="sm"
            icon="i-ph-code"
            :label="WORDS.reference"
            :to="REST_REFERENCE"
            external
            data-testid="docs-rest-reference"
          />
          <UButton
            v-if="explorerUrl"
            color="primary"
            variant="subtle"
            size="sm"
            icon="i-ph-compass"
            :label="WORDS.explorer"
            :to="explorerUrl"
            data-testid="docs-open-explorer"
          />
          <UButton
            color="neutral"
            variant="outline"
            size="sm"
            :icon="copied ? 'i-ph-check' : 'i-ph-copy'"
            :label="copied ? WORDS.copied : WORDS.copy"
            @click="copyMarkdown"
          />
          <UButton color="neutral" variant="outline" size="sm" icon="i-ph-file-text" :label="WORDS.markdown" :to="markdownUrl" target="_blank" />
          <UButton color="neutral" variant="outline" size="sm" icon="i-ph-pencil-simple" :label="WORDS.edit" :to="editUrl" target="_blank" />
        </template>
      </UPageHeader>

      <UPageBody>
        <!-- below the width of the sidebar: the navigation is a disclosure above the page -->
        <UCollapsible class="mb-6 lg:hidden">
          <UButton color="neutral" variant="outline" block trailing-icon="i-ph-caret-down" :label="WORDS.menu" />
          <template #content>
            <DocsSidebar :blocks="blocks" class="pt-2" />
          </template>
        </UCollapsible>
        <ContentRenderer :value="page" />
        <USeparator class="my-8" />
        <UContentSurround :surround="surround ?? []" />
      </UPageBody>

      <template v-if="links.length" #right>
        <UContentToc :links="links" :title="WORDS.toc" :aria-label="WORDS.toc" highlight />
      </template>
    </UPage>
  </div>
</template>
