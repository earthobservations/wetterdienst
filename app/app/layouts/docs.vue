<script setup lang="ts">
// The layout of the documentation (GH-4653): the sidebar beside the page. A layout is not made again when another page that has it is shown (the pages of
// the documentation are one component, `pages/docs/[...slug].vue`, made anew with every address), so a reader who chose a page by keyboard is still in a
// sidebar that is there, where it was scrolled to. The page (the heading, the text, the table of contents) is the
// slot's, and takes the focus on its heading when it is another page that is shown. Nothing here touches the document before the page is mounted.
const route = useRoute()
const path = computed(() => route.path.replace(/\/$/, '') || '/docs')

// the documentation's ground is white in light mode, not the app's paper (GH-5029, main.css): said on <html>, which the server
// writes too, so the page is not drawn on the paper first
useHead({ htmlAttrs: { 'data-docs': '' } })
// the reader's choice among the variants of an example, before the page is drawn (`useDocsTab`). Said by the server alone: a script the
// browser adds later has no nonce, which the content security policy refuses
if (import.meta.server)
  useHead({ script: [{ key: 'docs-tab', innerHTML: DOCS_TAB_SCRIPT, tagPosition: 'head' }] })

const { data: groups } = await useDocsNavigationFile()
const menu = computed(() => docsMenu(groups.value, path.value))
const menuLabel = computed(() => docsMenuLabel(groups.value, path.value))
provideDocsNavigation({ groups, crumbs: computed(() => docsCrumbs(groups.value, path.value)) })

// the current page is in view in the sidebar, which on the pages of the providers is longer than the window. Only the sidebar is scrolled:
// `scrollIntoView` would scroll the window as well, which it is not asked to. A page that is in view already leaves the sidebar where the
// reader scrolled it to
function showCurrentLink() {
  const link = document.querySelector('aside [aria-current="page"]')
  const aside = link?.closest('aside')
  if (!link || !aside)
    return
  // the part of the sidebar the reader sees: the sidebar's box can reach below the window's edge (it is laid out below the header, with room)
  const inner = aside.getBoundingClientRect()
  const top = Math.max(inner.top, 0)
  const bottom = Math.min(inner.bottom, window.innerHeight) - 24
  const at = link.getBoundingClientRect()
  if (at.top < top)
    aside.scrollTop -= top - at.top
  else if (at.bottom > bottom)
    aside.scrollTop += at.bottom - bottom
}
onMounted(showCurrentLink)
watch(path, async () => {
  await nextTick()
  showCurrentLink()
})
</script>

<template>
  <div class="frame py-8 max-lg:pt-0">
    <!-- the home has no menu beside it: the four parts it would list are the header's -->
    <UPage>
      <template v-if="path !== '/docs'" #left>
        <UPageAside>
          <DocsSidebar :menu="menu" :path="path" :label="menuLabel" />
        </UPageAside>
      </template>

      <slot />
    </UPage>
  </div>
</template>
