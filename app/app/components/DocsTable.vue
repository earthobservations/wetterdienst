<script setup lang="ts">
// A table of the documentation (GH-5037, GH-5058): Nuxt UI's `ProseTable`, whose wrapper scrolls sideways where the table is wider than its
// column. A browser does not make such a box focusable by itself in every case (Safari), so it takes the focus and has a name where, and only where, it
// scrolls: a table that fits is no stop of the keyboard. The server draws none, as it knows no width.
import { useResizeObserver } from '@vueuse/core'

const table = useTemplateRef('table')
const box = () => table.value?.$el as HTMLElement | undefined
/** The name of the box where it scrolls, or null where the table fits it */
const name = ref<string | null>(null)

/** The last heading of the page before the box, which says what the table is of */
function headingBefore(element: HTMLElement): string {
  for (let node: Element | null = element; node && !node.classList.contains('docs-prose'); node = node.parentElement) {
    for (let before = node.previousElementSibling; before; before = before.previousElementSibling) {
      if (/^H[1-6]$/.test(before.tagName))
        return before.textContent?.trim() ?? ''
    }
  }
  return ''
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
  const about = headingBefore(element) || [...element.querySelectorAll('thead th')].map(cell => cell.textContent?.trim()).filter(Boolean).join(', ')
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
