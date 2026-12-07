<script setup lang="ts">
import type { ContentNavigationItem } from '@nuxt/content'

// A page of the documentation (GH-3419): a file of `../docs`, converted by `modules/docs` and rendered by Nuxt Content. The navigation is
// the tree of the pages (the toctrees of `docs/`), the table of contents the page's own headings, and every page is also `<path>.md`.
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

const { data: page } = await useAsyncData(() => `docs:${path.value}`, () => isServerRoute.value ? Promise.resolve(null) : queryCollection('docs').path(path.value).first(), { watch: [path] })
if (!page.value && !isServerRoute.value)
  throw createError({ statusCode: 404, statusMessage: 'Page not found', fatal: true })

const { data: navigation } = await useAsyncData('docs:navigation', () => queryCollectionNavigation('docs'))
const { data: surround } = await useAsyncData(() => `docs:surround:${path.value}`, () => isServerRoute.value ? Promise.resolve([]) : queryCollectionItemSurroundings('docs', path.value, { fields: ['description'] }), { watch: [path] })

// the home first, then the pages and folders of the toctrees
const tree = computed(() => docsNavigation(navigation.value as ContentNavigationItem[] | null) as ContentNavigationItem[])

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

useHead({ title: () => page.value?.title ?? 'Documentation' })
useSeoMeta({ description: () => page.value?.description })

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
          <UContentNavigation :navigation="tree" highlight />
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
            <UContentNavigation :navigation="tree" highlight class="pt-2" />
          </template>
        </UCollapsible>
        <ContentRenderer :value="page" />
        <USeparator class="my-8" />
        <UContentSurround :surround="surround ?? []" />
      </UPageBody>

      <template v-if="links.length" #right>
        <UContentToc :links="links" :title="WORDS.toc" highlight />
      </template>
    </UPage>
  </div>
</template>
