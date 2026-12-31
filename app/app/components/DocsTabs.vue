<script setup lang="ts">
// The variants of one example of the documentation as tabs (GH-5029): what `<!-- tabs -->` of a page becomes (`modules/docs/convert.ts`).
// Every variant is in the page the server sends; which one is shown is said by styles (`main.css`), from the choice on <html>, so that a
// page without a script and a printed one show them all, one after the other with their labels. The tab pattern of WAI-ARIA: one stop
// of the Tab key, arrows, Home and End move and choose.
// the documentation is English; a page of the app gives its own words
const props = defineProps<{ tabs: string, block: string, labels?: Record<string, string>, listLabel?: string }>()

const LABELS: Record<string, string> = { python: 'Python', cli: 'Command line', rest: 'REST', mcp: 'MCP' }
// English, as the page around it says it is (`lang="en"`)
const LIST_LABEL = 'Ways to ask'

const names = computed(() => props.tabs.split(' '))
// the number of the block on its page (`convert.ts`): `useId` counts differently in the browser, where the renderer of the text loads
// its components one after the other
const uid = `docs-tabs-${props.block}`
provide('docs-tabs', uid)

const { choice, choose } = useDocsTab()
/** The variant that is shown: the chosen one where the block has it, else its first */
const active = computed(() => choice.value && names.value.includes(choice.value) ? choice.value : names.value[0]!)

const bar = useTemplateRef<HTMLElement>('bar')
async function select(name: string, focus = false) {
  // the blocks above this one change their heights with it: the bar stays where it is on the screen
  const before = bar.value?.getBoundingClientRect().top ?? 0
  choose(name)
  await nextTick()
  const moved = (bar.value?.getBoundingClientRect().top ?? 0) - before
  // (the example beside the text scrolls of its own, so it is there that the bar has moved, if it has)
  const scroller = bar.value?.closest<HTMLElement>('.docs-example')
  if (scroller && getComputedStyle(scroller).overflowY === 'auto')
    scroller.scrollBy({ top: moved, behavior: 'instant' })
  else
    window.scrollBy({ top: moved, behavior: 'instant' })
  if (focus)
    bar.value?.querySelector<HTMLElement>(`[data-for="${name}"]`)?.focus()
}

function onKeydown(event: KeyboardEvent) {
  if (event.altKey || event.ctrlKey || event.metaKey)
    return
  const at = names.value.indexOf(active.value)
  const last = names.value.length - 1
  const to = { ArrowRight: at === last ? 0 : at + 1, ArrowLeft: at === 0 ? last : at - 1, Home: 0, End: last }[event.key]
  if (to === undefined)
    return
  event.preventDefault()
  void select(names.value[to]!, true)
}
</script>

<template>
  <div class="docs-tabs-block">
    <div ref="bar" class="docs-tabbar" role="tablist" :aria-label="props.listLabel ?? LIST_LABEL" data-print="hide" @keydown="onKeydown">
      <button
        v-for="name in names"
        :id="`${uid}-tab-${name}`"
        :key="name"
        type="button"
        role="tab"
        :data-for="name"
        :aria-selected="name === active"
        :aria-controls="`${uid}-panel-${name}`"
        :tabindex="name === active ? 0 : -1"
        @click="select(name)"
      >
        {{ props.labels?.[name] ?? LABELS[name] }}
      </button>
    </div>
    <slot />
  </div>
</template>
