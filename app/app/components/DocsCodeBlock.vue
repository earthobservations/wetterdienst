<script setup lang="ts">
// A code block of the documentation (GH-4709): Nuxt UI's own, with the label of its copy button in English. The button's label is a string of Nuxt UI, which
// follows the language of the page around the documentation (`app.vue`), while the page (`pages/docs/[...slug].vue`) is English and says so (`lang="en"`):
// a screen reader would read a German label in English. Nuxt UI 4.13 passes on only the props of a button from the `copy` option of its code block (an
// `aria-label` there is dropped), and reads its locale through a composable that the first component to ask shares with all, so a locale given to this
// block alone is not heard in the browser: the block draws its copy button itself, placed as Nuxt UI places its own (`prose/pre` of its theme).
// The documentation has no catalogue of its own, so the words are here.
import { useClipboard } from '@vueuse/core'

defineOptions({ inheritAttrs: false })
const appConfig = useAppConfig()
const { copy, copied } = useClipboard()
const copyLabel = 'Copy code to clipboard'
const root = useTemplateRef<HTMLElement>('root')
function copyCode() {
  void copy(root.value?.querySelector('pre')?.textContent ?? '')
}
</script>

<template>
  <div ref="root" class="group relative isolate">
    <UButton
      :icon="copied ? appConfig.ui.icons.copyCheck : appConfig.ui.icons.copy"
      color="neutral"
      variant="outline"
      size="sm"
      :aria-label="copyLabel"
      class="absolute top-[11px] end-[11px] z-10 transition lg:opacity-0 lg:group-hover:opacity-100 lg:focus-visible:opacity-100"
      @click="copyCode"
    />
    <ProsePre v-bind="$attrs" :copy="false">
      <slot />
    </ProsePre>
  </div>
</template>
