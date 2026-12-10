<script setup lang="ts">
// A code block of the documentation (GH-4709): Nuxt UI's own, with the label of its copy button in English. The button's label is a string of Nuxt UI, which
// follows the language of the page around the documentation (`app.vue`), while the page (`pages/docs/[...slug].vue`) is English and says so (`lang="en"`):
// a screen reader would read a German label in English. The documentation has no catalogue of its own, so the words are here.
import type { ButtonProps } from '@nuxt/ui'

defineOptions({ inheritAttrs: false })
// the object is handed on to the copy button as its attributes (`v-bind`), where `aria-label` is one; its type lists the props only
const copy = { 'aria-label': 'Copy code to clipboard' } as ButtonProps
</script>

<template>
  <ProsePre v-bind="$attrs" :copy="copy">
    <slot />
  </ProsePre>
</template>
