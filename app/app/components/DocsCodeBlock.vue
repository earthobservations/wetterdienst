<script setup lang="ts">
// A code block of the documentation (GH-4709): Nuxt UI's own, with the label of its copy button in English. The button's label is a string of Nuxt UI, which
// follows the language of the page around the documentation (`app.vue`), while the page (`pages/docs/[...slug].vue`) is English and says so (`lang="en"`):
// a screen reader would read a German label in English. The block is given Nuxt UI's English locale to read its strings from, since Nuxt UI 4.13 passes on
// only the props of a button from the `copy` option of its code block (an `aria-label` there is dropped). The documentation has no catalogue of its own.
import { localeContextInjectionKey } from '@nuxt/ui/composables'
import { en } from '@nuxt/ui/locale'

defineOptions({ inheritAttrs: false })
provide(localeContextInjectionKey, ref(en))
</script>

<template>
  <ProsePre v-bind="$attrs" :copy="true">
    <slot />
  </ProsePre>
</template>
