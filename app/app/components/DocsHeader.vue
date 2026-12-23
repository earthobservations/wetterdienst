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
  const link = (event.target as Element).closest('a')
  if (!link)
    return
  // where this tab stays on its page (the link of the page shown, or one opened in another tab), nothing else takes the focus the closing
  // panel would hide
  const stays = event.ctrlKey || event.metaKey || event.shiftKey || link.pathname === path.value
  close()
  if (stays)
    details.value?.querySelector('summary')?.focus()
}
// Escape closes it and gives the focus back to its button (WCAG 2.1.2, 2.4.3)
// Escape is heard on the whole document, as in `useNavDisclosure`: a click on the panel's padding or a heading leaves the focus on the body.
// Not where the focus is in another layer (a dialog the search opened over the panel): its Escape is its own
useEventListener('keydown', (event: KeyboardEvent) => {
  const active = document.activeElement
  const elsewhere = active && active !== document.body && !details.value?.contains(active)
  if (event.key !== 'Escape' || !details.value?.open || elsewhere)
    return
  close()
  details.value.querySelector('summary')?.focus()
})
// (not a press in a dialog over the panel or on its backdrop: the focus goes back into the panel, which has to be there for it)
onClickOutside(details, close, { ignore: ['[role="dialog"]', '[data-slot="overlay"]'] })
// from 64 rem the side menu is beside the page and this one is not shown: closed, so that it does not cover the page again on the way back
watch(useHydratedMediaQuery('(min-width: 64rem)'), (isWide) => {
  if (isWide)
    close()
})
// the focus that leaves it closes it: what follows it in the order of the keyboard lies under its panel (WCAG 2.4.11). Not a press on
// something that takes no focus (`relatedTarget` null), which `onClickOutside` sees; nor a dialog opened over the panel (the search by its
// shortcut), which gives the focus back to the link it came from
function onFocusOut(event: FocusEvent) {
  const next = event.relatedTarget as Element | null
  if (next && !details.value?.contains(next) && !next.closest('[role="dialog"]'))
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
          <NuxtLink :to="localePath('/')" class="px-2 py-1.5 text-sm font-semibold whitespace-nowrap text-primary hover:underline max-sm:hidden">
            {{ t('shell.openApp') }}
          </NuxtLink>
          <SettingsMenu />
          <!-- without the side menu (no navigation file) there is nothing to open -->
          <details v-if="menu.length" ref="details" class="docs-menu lg:hidden" data-testid="docs-header-menu" @toggle="onToggle" @focusout="onFocusOut">
            <summary :aria-label="t('shell.docsMenu')">
              <UIcon name="i-ph-list" class="size-5" />
            </summary>
            <div ref="panel" class="docs-menu-panel" @click="onClick">
              <DocsSidebar :menu="menu" :path="path" :label="menuLabel" />
              <NuxtLink :to="localePath('/')" class="mt-4 block border-t border-default px-2.5 pt-4 text-sm font-semibold text-primary">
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
