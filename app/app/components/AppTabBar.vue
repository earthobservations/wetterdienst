<script setup lang="ts">
import { EXTERNAL, inSection, PLACES, PROJECT, REFERENCE_MENU } from '~/utils/sections'

// The navigation of the narrow layout (GH-3518): four tools as tabs at the foot of the window, where a thumb
// reaches them, and a fifth that opens the rest (the home page, the tools, the reference, the project,
// the settings) in a sheet. There are ten tools and a bar holds five items, so the bar holds four tools and
// the Menu; which four is the reader's choice (GH-3846, `useTabBar`), Forecast, Explorer, Stripes and Radar until
// they choose. The sheet lists all the tools in that order (GH-3934): the four of the bar first, each with a short
// line of the bar's colour at its left, then the ones that are only in the Menu, each with a lighter line, and no
// heading or rule between them. A line is no information to a screen reader, so each tool says in visually hidden
// text where it is ("in the bar", "only in the Menu"). The link to the chooser follows the tools. The tab of
// the page one is on is marked (`aria-current="page"`); where the page is one that has no tab but is in the sheet (a
// tool the reader left out of the bar, the reference and the project's pages, the settings) the Menu's tab is marked
// instead (`aria-current="true"`, which a screen reader says, and the bar over it), since the sheet is where it is
// (GH-3851). The home page and the legal pages mark nothing. The sheet is a dialog: the focus stays in it, Escape
// closes it and gives the focus back to its tab, and the page behind it is hidden from a screen reader while it is
// open (WCAG 2.1.2, 2.4.3, 4.1.2).
//
// In a window too low for two bars and a page between them (a phone on its side, 400 % zoom) the bar stops being
// fixed and stands under the header (main.css, `.app-tabbar`), so it never covers what it would scroll over.
const { t } = useI18n()
const localePath = useAppLocalePath()
const navTarget = useNavTarget()
const route = useRoute()
const pagePath = usePagePath()
const open = ref(false)
// the page behind the open sheet is held on iOS, and a finger in it moves nothing behind it (GH-3761)
useModalDialogHold(open, { layout: false })

// A sheet gives the focus back to its tab when it closes. On the way to the chooser of the bar (`/settings#bar`) the
// settings page takes the focus to the chooser's heading, which the tab would then take back, so the sheet is told to
// leave it where it is, once, when the link takes the reader somewhere else than where the reader already is.
const toChooser = ref(false)
function openChooser(event: MouseEvent) {
  // a click that opens the link elsewhere (a new tab, a new window, a download) leaves this page and its sheet as they are
  if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0)
    return
  toChooser.value = pagePath.value !== '/settings' || route.hash !== '#bar'
  open.value = false
}
function keepFocus(event: Event) {
  if (toChooser.value) {
    event.preventDefault()
    toChooser.value = false
  }
}

watch(() => route.path, () => {
  open.value = false
})
// the sheet belongs to the narrow layout: past the breakpoint the header shows the tools itself, and a dialog that
// is hidden with CSS would still hold the focus
const wide = useHydratedMediaQuery('(min-width: 64rem)')
watch(wide, (isWide) => {
  if (isWide)
    open.value = false
})

const isCurrent = (to: string) => to === '/' ? pagePath.value === '/' : inSection({ to }, pagePath.value)
const { barTools, menuTools } = useTabBar()
// every tool in the order of the list, the bar's first, each with the group it is in
const sheetTools = computed(() => [
  ...barTools.value.map(tool => ({ ...tool, group: 'bar' as const })),
  ...menuTools.value.map(tool => ({ ...tool, group: 'menu' as const })),
])
// the page is one that has no tab and is found in the sheet: a tool that is not in the bar, the reference, the project
// and the settings. The home page and the legal pages are not among them.
// (a section that is under Reference too is listed there and not again under the project: the sheet lists it once)
const projectSections = PROJECT.filter(section => !section.alsoIn?.includes('reference'))
const inSheet = computed(() => [...menuTools.value, PLACES, ...REFERENCE_MENU, ...PROJECT].some(section => isCurrent(section.to)))
</script>

<template>
  <nav :aria-label="t('shell.mainNav')" class="app-tabbar lg:hidden" data-print="hide">
    <ul class="grid h-full grid-cols-5">
      <li v-for="tool in barTools" :key="tool.key">
        <NuxtLink :to="navTarget(tool.to)" class="tabbar-item" :aria-current="isCurrent(tool.to) ? 'page' : undefined">
          <ToolTile :tile="tool.tile" :icon="tool.icon" size="1.625rem" />
          <span class="tabbar-label">{{ t(tool.label) }}</span>
        </NuxtLink>
      </li>
      <li>
        <!-- by its label, which is also what the button says: Label in Name (2.5.3) and the e2e suite's handle -->
        <button
          type="button"
          class="tabbar-item"
          :aria-label="t('header.menu')"
          aria-haspopup="dialog"
          :aria-expanded="open"
          :aria-current="inSheet ? 'true' : undefined"
          @click="open = true"
        >
          <span class="tile tile-navy" style="--tile-size: 1.625rem" aria-hidden="true"><UIcon name="i-ph-dots-three-outline-fill" /></span>
          <span class="tabbar-label" aria-hidden="true">{{ t('header.menu') }}</span>
        </button>
      </li>
    </ul>
  </nav>

  <UModal
    v-model:open="open"
    :content="{ onCloseAutoFocus: keepFocus }"
    :title="t('header.menu')"
    :ui="{
      content: 'menu-sheet max-w-none sm:max-w-lg w-full sm:w-[calc(100vw-2rem)] top-auto bottom-0 sm:bottom-auto sm:top-1/2 left-0 sm:left-1/2 translate-x-0 sm:-translate-x-1/2 translate-y-0 sm:-translate-y-1/2 rounded-b-none sm:rounded-b-2xl max-h-[min(88dvh,44rem)]',
      body: 'p-0 sm:p-0 overflow-y-auto',
    }"
  >
    <!-- the label in the language of the app, which Nuxt UI's own is only for the two it ships -->
    <template #close="{ ui }">
      <UButton
        icon="i-ph-x"
        color="neutral"
        variant="ghost"
        :aria-label="t('common.close')"
        :class="ui.close()"
      />
    </template>
    <template #body>
      <nav :aria-label="t('header.menu')" class="px-3 py-3 space-y-4" data-print="no-urls">
        <section>
          <h2 class="px-3 pb-1.5 text-xs font-semibold uppercase tracking-wider text-muted">
            {{ t('shell.tools') }}
          </h2>
          <ul class="grid grid-cols-1 gap-0.5">
            <li>
              <NuxtLink :to="localePath('/')" class="sheet-link" :aria-current="isCurrent('/') ? 'page' : undefined" @click="open = false">
                <span class="tile tile-navy" style="--tile-size: 2rem" aria-hidden="true"><UIcon name="i-ph-house-fill" /></span>
                {{ t('nav.home') }}
              </NuxtLink>
            </li>
            <li v-for="tool in sheetTools" :key="tool.key" :data-tool="tool.key">
              <NuxtLink :to="navTarget(tool.to)" class="sheet-link sheet-tool" :data-group="tool.group" :aria-current="isCurrent(tool.to) ? 'page' : undefined" @click="open = false">
                <span class="tool-mark" aria-hidden="true" />
                <ToolTile :tile="tool.tile" :icon="tool.icon" size="2rem" />
                {{ t(tool.label) }}<span class="sr-only">, {{ t(tool.group === 'bar' ? 'shell.toolInBar' : 'shell.toolMenuOnly') }}</span>
              </NuxtLink>
            </li>
            <li>
              <NuxtLink :to="localePath(PLACES.to)" class="sheet-link" :aria-current="isCurrent(PLACES.to) ? 'page' : undefined" @click="open = false">
                <ToolTile :tile="PLACES.tile" :icon="PLACES.icon" size="2rem" />
                {{ t(PLACES.label) }}
              </NuxtLink>
            </li>
            <li>
              <NuxtLink :to="localePath('/settings#bar')" class="sheet-link" @click="openChooser">
                <UIcon name="i-ph-sliders-horizontal" class="size-5 shrink-0 text-muted" />
                {{ t('settings.bar.title') }}
              </NuxtLink>
            </li>
          </ul>
        </section>
        <section>
          <h2 class="px-3 pb-1.5 text-xs font-semibold uppercase tracking-wider text-muted">
            {{ t('shell.reference') }}
          </h2>
          <ul class="grid grid-cols-1 gap-0.5">
            <li v-for="section in REFERENCE_MENU" :key="section.key">
              <NuxtLink :to="localePath(section.to)" class="sheet-link" :aria-current="isCurrent(section.to) ? 'page' : undefined" @click="open = false">
                <UIcon :name="section.icon" class="size-5 shrink-0 text-muted" />
                {{ t(section.label) }}
              </NuxtLink>
            </li>
          </ul>
        </section>
        <section>
          <h2 class="px-3 pb-1.5 text-xs font-semibold uppercase tracking-wider text-muted">
            {{ t('shell.project') }}
          </h2>
          <ul class="grid grid-cols-1 gap-0.5">
            <li v-for="section in projectSections" :key="section.key">
              <NuxtLink :to="localePath(section.to)" class="sheet-link" :aria-current="isCurrent(section.to) ? 'page' : undefined" @click="open = false">
                <UIcon :name="section.icon" class="size-5 shrink-0 text-muted" />
                {{ t(section.label) }}
              </NuxtLink>
            </li>
            <li v-for="link in EXTERNAL" :key="link.key">
              <a :href="link.to" target="_blank" class="sheet-link">
                <UIcon :name="link.icon" class="size-5 shrink-0 text-muted" />
                {{ t(link.label) }}
                <UIcon name="i-ph-arrow-up-right" class="ms-auto size-4 shrink-0 text-muted" />
              </a>
            </li>
          </ul>
        </section>
      </nav>
    </template>
  </UModal>
</template>
