<script setup lang="ts">
import { sidebarNeedsRebuild } from '~/utils/docs-focus'

// The layout of the documentation (GH-4653): the sidebar beside the page. A layout is not made again when another page that has it is shown (the pages of
// the documentation are one component, `pages/docs/[...slug].vue`, made anew with every address), so a reader who chose a page by keyboard is still in a
// sidebar that is there, with its groups as they were opened and where it was scrolled to. The page (the heading, the text, the table of contents) is the
// slot's, and takes the focus on its heading when it is another page that is shown. Nothing here touches the document before the page is mounted.
const route = useRoute()
const path = computed(() => route.path.replace(/\/$/, '') || '/docs')

// the documentation's ground is white in light mode, not the app's paper (GH-5029, main.css): said on <html>, which the server
// writes too, so the page is not drawn on the paper first
useHead({ htmlAttrs: { 'data-docs': '' } })

// the file is asked for with the build's id, so that a deploy that changes the toctrees is not served the sidebar of the one before from the
// browser's cache (the server keeps its hour); a file that is not a list (the app's shell, which answers a missing file with a 200) is no sidebar
const { app: { buildId } } = useRuntimeConfig()
const { data: groups } = await useAsyncData('docs:navigation', () => $fetch<unknown>(`${DOCS_NAVIGATION_URL}?v=${encodeURIComponent(buildId)}`, { responseType: 'json' }), {
  transform: asNavigation,
  default: () => [],
  // not on the server of `nuxt dev`: Nitro's own fetch finds none of the files of `public/` there (the dev server serves them itself), so the sidebar is the browser's
  server: !import.meta.dev,
})

// only the group of the current page, and the pages on the way to it, are open when the sidebar is made; the rest are closed until the reader opens
// them. The sidebar is kept from page to page, so what the reader opened by hand stays open. A page that the sidebar does not show (reached by a link in
// a page, "Next", the search) has the sidebar made anew, which is the one time what was opened is lost, and the page is in view in it
const blocks = computed(() => navigationBlocks(groups.value, path.value))
provideDocsNavigation({ groups, blocks })
const sidebarKey = ref(0)

// the current page is in view in the sidebar, which on a deep page (a resolution of a provider's network) is longer than the window. Only
// the sidebar is scrolled: `scrollIntoView` would scroll the window as well, which it is not asked to. A page that is in view already leaves
// the sidebar where the reader scrolled it to
// (the groups that are open are drawn a frame or two after the page, and open with an animation of 200 ms, so the link is looked for for
// a few frames and put in view again when the groups have settled)
function currentLink(): Element | null {
  return document.querySelector('aside [aria-current="page"]')
}
function placeCurrentLink(): boolean {
  const link = currentLink()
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
watch(path, async (current) => {
  await nextTick()
  if (sidebarNeedsRebuild(groups.value, current, currentLink() !== null))
    sidebarKey.value++
  showCurrentLink()
})
</script>

<template>
  <div class="frame py-8">
    <UPage>
      <template #left>
        <UPageAside>
          <DocsSidebar :key="sidebarKey" :blocks="blocks" />
        </UPageAside>
      </template>

      <slot />
    </UPage>
  </div>
</template>
