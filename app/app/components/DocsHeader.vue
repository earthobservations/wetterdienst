<script setup lang="ts">
// The header of the documentation (GH-5029), in place of the app's (`AppHeader.vue`): the four parts of the documentation, the app's
// search and settings, and the way back to the app. From 64 rem it is one row; below that the parts stand in a row of their own, and the
// side menu, which has no column there, is a disclosure of the header: a `<details>`, so it opens without a script, and is reached from
// wherever the reader has scrolled to. The app's tools stay where they are below 64 rem, in the tab bar at the foot (`AppTabBar.vue`).
const { t } = useI18n()
const route = useRoute()
const localePath = useAppLocalePath()
const path = computed(() => route.path.replace(/\/$/, '') || '/docs')

// not awaited: the header is drawn at once, and the server waits for the file where it renders the header
const { data: groups } = useDocsNavigationFile()
const current = computed(() => sectionOfPath(groups.value, path.value)?.key ?? null)
const menu = computed(() => docsMenu(groups.value, path.value))
const menuLabel = computed(() => docsMenuLabel(groups.value, path.value))
const sections = computed(() => sectionsOffered(groups.value))

// The way back to the app takes this header away with the link the focus was on: the focus goes to the page's `main`, as the skip link's
// does, not to nothing (WCAG 2.4.3). Only for that link: a page of the documentation takes the focus itself
let toApp = false
function leaveForApp() {
  toApp = true
}
onBeforeUnmount(() => {
  if (toApp)
    void nextTick(() => document.getElementById('content')?.focus({ preventScroll: true }))
})

// the search's word, where there is room for it beside the four parts and the link to the app
const wide = useHydratedMediaQuery('(min-width: 80rem)')

// ---- the side menu below 64 rem ---------------------------------------------------------------------------------------
const details = useTemplateRef<HTMLDetailsElement>('details')
const panel = useTemplateRef<HTMLElement>('panel')
function close() {
  if (details.value)
    details.value.open = false
}
// another page closes it, and so does its link to the page that is shown
watch(() => route.fullPath, close)
function onClick(event: MouseEvent) {
  if ((event.target as Element).closest('a'))
    close()
}
// Escape closes it and gives the focus back to its button (WCAG 2.1.2, 2.4.3)
function onEscape() {
  if (!details.value?.open)
    return
  close()
  details.value.querySelector('summary')?.focus()
}
onClickOutside(details, close)
// the focus that leaves it closes it: what follows it in the order of the keyboard lies under its panel (WCAG 2.4.11). Not a press on
// something that takes no focus (`relatedTarget` null), which `onClickOutside` sees
function onFocusOut(event: FocusEvent) {
  if (event.relatedTarget && !details.value?.contains(event.relatedTarget as Node))
    close()
}
// the current page is in view in the panel when it opens: the pages of the providers are longer than a phone's window. From the top, as
// the panel may still be scrolled as the page before left it
function onToggle() {
  if (!details.value?.open || !panel.value)
    return
  panel.value.scrollTop = 0
  const link = panel.value.querySelector<HTMLElement>('[aria-current="page"]')
  if (!link)
    return
  const below = link.getBoundingClientRect().bottom - panel.value.getBoundingClientRect().bottom
  if (below > 0)
    panel.value.scrollTop = below + panel.value.clientHeight / 2
}
</script>

<template>
  <header class="app-header docs-header" data-print="hide">
    <div class="frame flex h-full flex-col lg:flex-row lg:items-center lg:gap-6">
      <div class="flex min-h-0 flex-1 items-center gap-2 lg:contents">
        <NuxtLink to="/docs" class="brand -ms-1.5 flex min-w-0 items-center gap-2 rounded-lg p-1.5 max-sm:min-h-11" :aria-current="path === '/docs' ? 'page' : undefined" lang="en">
          <img src="/icon.svg" alt="" width="32" height="32" class="size-8 shrink-0 max-sm:size-7">
          <span class="docs-brand-name truncate text-lg font-bold tracking-tight text-highlighted max-sm:text-base">Wetterdienst</span>
          <span class="text-lg text-muted max-sm:text-base">Docs</span>
        </NuxtLink>

        <DocsSectionTabs :sections="sections" :current="current" :path="path" class="h-full max-lg:hidden" />

        <div class="ms-auto flex items-center gap-0.5 sm:gap-1.5 lg:order-last">
          <AppSearch :labelled="wide" />
          <NuxtLink :to="localePath('/')" @click="leaveForApp" class="px-2 py-1.5 text-sm font-semibold whitespace-nowrap text-primary hover:underline max-sm:hidden">
            {{ t('shell.openApp') }}
          </NuxtLink>
          <SettingsMenu />
          <!-- without the side menu (no navigation file) there is nothing to open -->
          <details v-if="menu.length" ref="details" class="docs-menu lg:hidden" data-testid="docs-header-menu" @toggle="onToggle" @keydown.esc="onEscape" @focusout="onFocusOut">
            <summary :aria-label="t('shell.docsMenu')">
              <UIcon name="i-ph-list" class="size-5" />
            </summary>
            <div ref="panel" class="docs-menu-panel" @click="onClick">
              <DocsSidebar :menu="menu" :path="path" :label="menuLabel" />
              <NuxtLink :to="localePath('/')" @click="leaveForApp" class="mt-4 block border-t border-default px-2.5 pt-4 text-sm font-semibold text-primary">
                {{ t('shell.openApp') }}
              </NuxtLink>
            </div>
          </details>
        </div>
      </div>

      <DocsSectionTabs :sections="sections" :current="current" :path="path" class="lg:hidden" />
    </div>
  </header>
</template>
