<script setup lang="ts">
// Inline code of the documentation (GH-5029): Nuxt UI's own, with no break after a sign inside a word (`app/utils/docs-code-words.ts`)
import type { VNode } from 'vue'

defineOptions({ inheritAttrs: false })
const slots = defineSlots<{ default?: () => VNode[] }>()

// the content of inline code is text: anything else is left as it is
function content() {
  const nodes = slots.default?.() ?? []
  if (!nodes.every(node => typeof node.children === 'string'))
    return nodes
  return codePieces(nodes.map(node => node.children).join('')).flatMap((piece) => {
    if (piece.nowrap)
      return [h('span', { class: 'docs-nowrap' }, piece.text)]
    return piece.join ? [h('span', { class: ['docs-join', `docs-join-${piece.join}`, piece.length ? `docs-join-len-${piece.length}` : ''] }), piece.text] : [piece.text]
  })
}
</script>

<template>
  <ProseCode v-bind="$attrs">
    <component :is="content" />
  </ProseCode>
</template>
