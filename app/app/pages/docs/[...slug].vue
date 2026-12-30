<script setup lang="ts">
import type { ContentSurroundLink } from '@nuxt/ui'
import { createReusableTemplate } from '@vueuse/core'
import { docsRedirect } from '#shared/utils/docs-redirects'
import { canonicalUrl } from '#shared/utils/seo'
import DocsCodeBlock from '~/components/DocsCodeBlock.vue'
import DocsInlineCode from '~/components/DocsInlineCode.vue'
import DocsTab from '~/components/DocsTab.vue'
import DocsTable from '~/components/DocsTable.vue'
import DocsTabs from '~/components/DocsTabs.vue'
import LiveEstimateNotLoaded from '~/components/LiveEstimateNotLoaded.vue'

// A page of the documentation (GH-3419): a file of `../docs`, converted by `modules/docs` and rendered by Nuxt Content. The navigation is
// the toctrees of `docs/` (`/docs-navigation.json`: the captions of the root's toctrees are its groups), the table of contents the page's
// own headings, and every page is also `<path>.md`. The routes are the paths of the files. The sidebar is the layout's (`layouts/docs.vue`), which
// stays while this page is made anew with every address; so the page takes the focus on its heading when the reader has come to it from another (GH-4653).
definePageMeta({ layout: 'docs' })
// the documentation is English: it has one URL, with no prefix of a language (GH-4669)
defineI18nRoute(false)
// the link to a page of the app is in the language of the page around the documentation (GH-4669)
const localePath = useAppLocalePath()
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
if (!page.value && !isServerRoute.value && !moved) {
  // a page that was removed (the river networks', GH-5282) is redirected by the server, which a click inside the app never asks: a backend from before the
  // removal still lists its providers, and their pages link here
  const redirected = docsRedirect(path.value)
  if (!redirected)
    throw createError({ statusCode: 404, statusMessage: 'Page not found', fatal: true })
  await navigateTo(redirected, { replace: true })
}

// the navigation is the layout's (`layouts/docs.vue`): the path above the title, and the groups for the neighbours
const { groups, crumbs } = useDocsNavigation()

// the previous and next page are those of the walk of the toctrees, with the description of each from the page. The key is the page's own:
// a page is a new instance with every address, and a fixed key would hand it the entry of the page before (its "Next" would be itself)
const around = computed(() => neighbours(groups.value, path.value))
const { data: surround } = await useAsyncData(() => `docs:surround:${path.value}`, async () => {
  const [before, after] = around.value
  const paths = [before?.path, after?.path].filter((value): value is string => !!value)
  const described = paths.length ? await queryCollection('docs').where('path', 'IN', paths).select('path', 'description').all() : []
  const link = (page: { title: string, path: string } | null) => page ? { ...page, description: cardDescription(described.find(row => row.path === page.path)?.description ?? '') } : undefined
  return [link(before), link(after)] as ContentSurroundLink[]
})

// a page of a network (`/docs/data/provider/dwd/observation`) opens the explorer on it, where the app has that provider and network
// (the providers are asked for on those pages only: no other page of the documentation needs them, and none needs the backend)
const { data: providers, execute: askProviders } = useProviders({ immediate: false })
// the server waits for them (the page is drawn with the button), and the browser takes them from the payload
if (import.meta.server && isNetworkPage(path.value))
  await askProviders()
watch(path, (current) => {
  if (isNetworkPage(current) && !providers.value)
    void askProviders()
}, { immediate: true })
const explorerUrl = computed(() => explorerForDocsPath(path.value, providers.value?.providers))

// the images of the app's own site are drawn from the origin the page is on, so that every instance shows its own under `img-src 'self'` (GH-4586);
// the served `.md` keeps the hosted instance's address
const rendered = computed(() => page.value ? withOwnImages(page.value) : page.value)

/** The headings of the page, to the depth its front matter asks for (the TOC of a reference of hundreds of entries lists its sections) */
interface TocLink { id: string, depth: number, text: string, children?: TocLink[] }
function cut(links: TocLink[], depth: number): TocLink[] {
  return links.filter(link => link.depth <= depth).map(link => ({ ...link, children: link.children ? cut(link.children, depth) : undefined }))
}
// the first paragraph is set as a lead where the page opens with one (`app/utils/docs-lead.ts`)
const lead = computed(() => hasLead(page.value?.body))
// the home is laid out of its own (no menu beside it, no table of contents, no neighbours); a page with an example in a part of its own
// shows it beside the text on a wide screen, where its table of contents would stand (`main.css`)
const home = computed(() => path.value === '/docs')
const example = computed(() => hasPart(page.value?.body, 'docs-example'))
const links = computed(() => cut((page.value?.body.toc?.links ?? []) as TocLink[], page.value?.tocDepth ?? 3))
const markdownUrl = computed(() => path.value === '/docs' ? '/docs.md' : `${path.value}.md`)
const editUrl = computed(() => `https://github.com/earthobservations/wetterdienst/edit/main/${page.value?.source}`)
// the page's title is a heading its links to `#<title>` name (Sphinx's was): the header has its id
const titleId = computed(() => page.value?.titleId)

// a link out there names the id Sphinx gave a heading (`#migrating-from-0-139-0`, `#term-wind_speed`), which the page does not have: the
// reader is taken to the heading the page's `aliases` name for it, as to any anchor (the router does not scroll on a first load)
useRevealHash({ auto: true, fallback: id => page.value?.aliases?.[id] })

// the heading takes the focus when this page is shown after another (GH-4653, WCAG 2.4.3): the link that was chosen is no longer the page's, and a
// keyboard and a screen reader go on from the new page's top. Not on the first load of a page. Where the address has an anchor the focus goes to its
// target, which is a heading of the text that has no tabindex (`useRevealHash` focuses only what can have the focus, so it has scrolled to it and no more),
// and to this page's heading where there is no such target. `preventScroll`: the router has scrolled the page to its top, to the anchor, or back to where
// the reader was (the back button)
const heading = ref<HTMLElement | null>(null)
const pageRoot = ref<HTMLElement | null>(null)
const arrivedFromAnotherPage = useState('docs:focus-heading', () => false)
onMounted(async () => {
  if (!heading.value || !arrivedFromAnotherPage.value)
    return
  arrivedFromAnotherPage.value = false
  let target: HTMLElement | null = heading.value
  if (route.hash) {
    // after the reveal of the anchor (`useRevealHash`, one tick on)
    await nextTick()
    await nextTick()
    let id = route.hash.slice(1)
    try {
      id = decodeURIComponent(id)
    }
    catch {}
    const other = page.value?.aliases?.[id]
    // only what the page has (not the shell's `#content`, or the sidebar), and its header, which holds the buttons too, is its heading
    const inPage = (wanted: string) => pageRoot.value?.querySelector<HTMLElement>(`[id="${CSS.escape(wanted)}"]`) ?? null
    const anchored = inPage(id) ?? (other ? inPage(other) : null)
    if (anchored && !anchored.contains(heading.value)) {
      if (!anchored.matches('a[href], button, input, select, textarea, summary, [tabindex]')) {
        // a heading of the text is no control: no ring, as for the page's own
        anchored.setAttribute('tabindex', '-1')
        anchored.style.outline = 'none'
      }
      target = anchored
    }
  }
  target.focus({ preventScroll: true })
})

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
// what can be done with the page: in its head, and on the home below it
const [DefineActions, ReuseActions] = createReusableTemplate()
// one object, not one for each render: ContentRenderer reads its tags again where this changes
// (the live example of interpolation and summary is a chunk of its own, GH-5175: the other documentation pages may prefetch it, but not its map and chart.
// A chunk that is gone, as after a redeploy, would otherwise take the whole article with it, so it has its own message. It stands behind a plain
// component, as the content's renderer loads an async component itself before it draws the page, and one that fails there fails all of it)
const LiveEstimate = defineAsyncComponent({ loader: () => import('~/components/DocsLiveEstimate.vue'), errorComponent: LiveEstimateNotLoaded })
const DocsLiveEstimate = (props: { mode: string }) => h(LiveEstimate, { mode: props.mode })
const contentComponents = { 'pre': DocsCodeBlock, 'code': DocsInlineCode, 'table': DocsTable, 'docs-tabs': DocsTabs, 'docs-tab': DocsTab, 'docs-live-estimate': DocsLiveEstimate }
const WORDS = { page: 'Copy page', copied: 'Copied', copy: 'Copy as Markdown', markdown: 'View as Markdown', edit: 'Edit on GitHub', path: 'Breadcrumb', toc: 'On this page', explorer: 'Open in explorer', reference: 'REST API reference' }

// the toast is not part of the page: it is drawn by the app's toaster, outside the page's `lang="en"`, and announced through a live region that takes no
// attributes, so it is in the language of the page around the documentation (the catalogue's, GH-4723), like the chrome
const { t } = useI18n()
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
    toast.add({ title: t('common.pageNotCopied'), color: 'error' })
  }
}

// what can be done with the page as a text, in one menu (GH-5029). The two links leave the app: a file of the server and GitHub
const pageActions = computed(() => [
  { label: WORDS.copy, icon: 'i-ph-copy', onSelect: copyMarkdown },
  { label: WORDS.markdown, icon: 'i-ph-file-text', to: markdownUrl.value, target: '_blank', external: true },
  { label: WORDS.edit, icon: 'i-ph-pencil-simple', to: editUrl.value, target: '_blank', external: true },
])
</script>

<template>
  <!-- the layout's grid (`layouts/docs.vue`) gives this page the 8 of its 10 columns that are not the sidebar's: the same grid again, of 8, so that the page and
       its table of contents have the widths they had beside the sidebar -->
  <!-- the page is English, in a page around it that may be in another language (`lang`, GH-4709, WCAG 3.1.2): the heading, the buttons, the text, the table of
       contents and the neighbours. The words of Nuxt UI inside it follow the page around it, and are set in English where the page has one (`DocsCodeBlock`) -->
  <div v-if="page" ref="pageRoot" lang="en" data-testid="docs-page" :class="{ 'docs-home': home, 'docs-has-example': example }">
    <DefineActions>
      <!-- Swagger UI is a page of the server, so a link that leaves the router (`external`) -->
      <UButton
        v-if="path === '/docs'"
        color="primary"
        icon="i-ph-code"
        :label="WORDS.reference"
        :to="REST_REFERENCE"
        external
        data-testid="docs-rest-reference"
      />
      <UButton
        v-if="explorerUrl"
        color="primary"
        icon="i-ph-compass"
        :label="WORDS.explorer"
        :to="localePath(explorerUrl)"
        data-testid="docs-open-explorer"
      />
      <!-- not portalled: the menu is in the page, and so in its language (`lang="en"`, above), and above what follows it there. Not modal, or
           the page around it, its own button among it, would be hidden from assistive technology and could not be scrolled -->
      <UDropdownMenu :items="pageActions" :portal="false" :modal="false" :content="{ align: 'end' }" :ui="{ content: 'z-20' }">
        <UButton
          color="neutral"
          variant="outline"
          :icon="copied ? 'i-ph-check' : 'i-ph-copy'"
          trailing-icon="i-ph-caret-down"
          :label="copied ? WORDS.copied : WORDS.page"
          data-testid="docs-page-menu"
          data-print="hide"
        />
      </UDropdownMenu>
    </DefineActions>
    <UPage :ui="{ root: 'lg:grid-cols-8', center: home || !links.length ? 'lg:col-span-8' : example ? 'lg:col-span-6 xl:col-span-8' : 'lg:col-span-6' }">
      <!-- where the page is, above its title (GH-5029); for a page of Data the server's structured data names the same pages (`seoHead`) -->
      <nav v-if="crumbs.length" class="docs-crumbs" :aria-label="WORDS.path" data-testid="docs-crumbs">
        <ol>
          <li v-for="crumb in crumbs" :key="crumb.path">
            <NuxtLink :to="crumb.path">
              {{ crumb.title }}
            </NuxtLink>
          </li>
        </ol>
      </nav>
      <!-- no description under the title: it is the first paragraph of the page, which the page repeats; it is for the meta tag and llms.txt -->
      <UPageHeader :id="titleId" :as="{ root: 'div', title: 'div' }" :ui="{ root: 'docs-head border-b-0 py-0', wrapper: 'flex flex-row flex-wrap items-start justify-between gap-4 lg:flex-row lg:items-start' }">
        <template #title>
          <!-- takes the focus by script when the reader has come from another page (`tabindex` -1: no stop of the keyboard), and draws no ring for it, as the other pages' headings -->
          <h1 ref="heading" tabindex="-1" class="focus-visible:outline-none">
            {{ page.title }}
          </h1>
        </template>
        <template v-if="!home" #links>
          <ReuseActions />
        </template>
      </UPageHeader>

      <!-- the list of the headings where the example has its place beside the text (`main.css`) -->
      <details v-if="example && links.length" class="docs-toc-inline" data-testid="docs-toc-inline" data-print="hide">
        <summary>{{ WORDS.toc }}</summary>
        <ul>
          <li v-for="link in links" :key="link.id">
            <NuxtLink :to="`#${link.id}`">
              {{ link.text }}
            </NuxtLink>
            <ul v-if="link.children?.length">
              <li v-for="child in link.children" :key="child.id">
                <NuxtLink :to="`#${child.id}`">
                  {{ child.text }}
                </NuxtLink>
              </li>
            </ul>
          </li>
        </ul>
      </details>

      <UPageBody class="docs-body mt-5">
        <ContentRenderer :value="rendered!" :components="contentComponents" class="docs-prose" :class="{ 'docs-has-lead': lead }" />
        <!-- the home has them below its text: above it they would stand between the page's name and its headline -->
        <div v-if="home" class="mt-8 flex flex-wrap gap-3">
          <ReuseActions />
        </div>
        <template v-else>
          <USeparator class="my-8" />
          <!-- the description is a sentence (`cardDescription`), which no line limit cuts -->
          <UContentSurround :surround="surround ?? []" :ui="{ linkDescription: 'line-clamp-none' }" />
        </template>
      </UPageBody>

      <template v-if="links.length && !home" #right>
        <UContentToc :links="links" :title="WORDS.toc" :aria-label="WORDS.toc" highlight class="docs-toc" :class="{ 'xl:hidden': example }" data-print="hide" />
      </template>
    </UPage>
  </div>
</template>
