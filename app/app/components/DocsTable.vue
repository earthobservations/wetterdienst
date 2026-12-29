<script setup lang="ts">
// A table of the documentation (GH-5037, GH-5058): Nuxt UI's `ProseTable`, whose wrapper scrolls sideways where the table is wider than its
// column. A browser does not make such a box focusable by itself in every case (Safari), so it takes the focus and has a name where, and only where, it
// scrolls: a table that fits is no stop of the keyboard. The server draws none, as it knows no width.
import { useResizeObserver } from '@vueuse/core'

const table = useTemplateRef('table')
const box = () => table.value?.$el as HTMLElement | undefined
/** The name of the box where it scrolls, or null where the table fits it */
const name = ref<string | null>(null)

/**
 * What the table is of: the last heading of the text before the box. A page of datasets has the same headings under each of them (`parameters`), so a
 * heading that the text has twice is told by the one it is under as well ("kl, parameters"), up to the first that the text has once.
 */
function headingsBefore(element: HTMLElement): string {
  const headings = [...element.closest('.docs-prose')?.querySelectorAll('h1, h2, h3, h4, h5, h6') ?? []]
  const before = headings.filter(heading => heading.compareDocumentPosition(element) & Node.DOCUMENT_POSITION_FOLLOWING)
  const text = (heading: Element) => heading.textContent?.trim() ?? ''
  const named: string[] = []
  // the tag's digit is the heading's level: a smaller one is further up
  let level = 7
  for (const heading of before.reverse()) {
    const own = Number(heading.tagName[1])
    if (own >= level)
      continue
    level = own
    named.unshift(text(heading))
    if (headings.filter(other => text(other) === text(heading)).length === 1)
      break
  }
  return named.filter(Boolean).join(', ')
}

function measure() {
  const element = box()
  if (!element)
    return
  // a table that is not shown (in another tab, in a closed block) has no width: it is measured when it gets one
  if (element.scrollWidth <= element.clientWidth + 1) {
    name.value = null
    return
  }
  const about = headingsBefore(element) || [...element.querySelectorAll('thead th')].map(cell => cell.textContent?.trim()).filter(Boolean).join(', ')
  name.value = about ? `Table: ${about}` : 'Table'
}

// the box changes with the window and with being shown, the table in it with the arrival of the font
useResizeObserver(() => [box(), box()?.querySelector('table')], measure)
onMounted(() => {
  measure()
  void document.fonts?.ready.then(measure)
})
</script>

<template>
  <ProseTable ref="table" v-bind="name ? { 'tabindex': '0', 'role': 'group', 'aria-label': name } : {}">
    <slot />
  </ProseTable>
</template>
