<script setup lang="ts">
// The documentation prototype (GH-3419): a page of `../docs`, converted by `modules/docs-proto` and rendered by Nuxt
// Content. The navigation is the tree of the pages, the table of contents the page's own headings, and every page is also
// `<path>.md`. Nothing here is the app's own: remove this folder with `docs-proto/` and `content.config.ts` to remove it.
const route = useRoute()
const path = computed(() => route.path.replace(/\/$/, '') || '/docs')

const { data: page } = await useAsyncData(() => `docs:${path.value}`, () => queryCollection('docs').path(path.value).first(), { watch: [path] })
if (!page.value)
  throw createError({ statusCode: 404, statusMessage: 'Page not found', fatal: true })

const { data: navigation } = await useAsyncData('docs:navigation', () => queryCollectionNavigation('docs'))
const { data: surround } = await useAsyncData(() => `docs:surround:${path.value}`, () => queryCollectionItemSurroundings('docs', path.value, { fields: ['description'] }), { watch: [path] })

const tree = computed(() => navigation.value?.[0]?.children ?? navigation.value ?? [])
/** The headings of the page, to the depth its front matter asks for (the TOC of a reference of hundreds of entries lists the modules) */
interface TocLink { id: string, depth: number, text: string, children?: TocLink[] }
function cut(links: TocLink[], depth: number): TocLink[] {
  return links.filter(link => link.depth <= depth).map(link => ({ ...link, children: link.children ? cut(link.children, depth) : undefined }))
}
const links = computed(() => cut((page.value?.body.toc?.links ?? []) as TocLink[], page.value?.tocDepth ?? 3))
const markdownUrl = computed(() => `${path.value}.md`)
const editUrl = computed(() => `https://github.com/earthobservations/wetterdienst/edit/main/${page.value?.source}`)

useHead({ title: () => page.value?.title ?? 'Documentation' })
useSeoMeta({ description: () => page.value?.description })

// the documentation is English (the prototype has no catalogue of its own: GH-3419), so the words are here, not in `t()`
const WORDS = { copy: 'Copy page', copied: 'Copied', markdown: 'Markdown', edit: 'Edit on GitHub', menu: 'Documentation menu', toc: 'On this page' }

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

      <UPageHeader :title="page.title" :description="page.description" :ui="{ root: 'pb-6', description: 'line-clamp-3' }">
        <template #links>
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
