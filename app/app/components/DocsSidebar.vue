<script setup lang="ts">
import type { ContentNavigationItem } from '@nuxt/content'
import type { DocsNavBlock } from '~/utils/docs-navigation'

// The sidebar of the documentation (GH-3419, GH-4672): the blocks of `navigationBlocks`, each a navigation of its own under the heading of its
// section (`Web app`, `Library & API`), so that the two are apart at a glance and each is a landmark with its name for assistive technology.
// The documentation is English (it has no catalogue of its own), so the words are the sections' own, and the sidebar says so (`lang="en"`, GH-4709, WCAG 3.1.2):
// the page around it may be in another language.
defineProps<{ blocks: DocsNavBlock[] }>()
const id = useId()
</script>

<template>
  <div class="docs-sidebar grid gap-6" lang="en" data-testid="docs-sidebar">
    <div
      v-for="(block, index) in blocks"
      :key="block.label"
      :data-testid="`docs-block-${index}`"
    >
      <h2 v-if="block.heading" :id="`${id}-${index}`" class="pb-2.5 text-sm font-medium text-muted">
        {{ block.heading }}
      </h2>
      <UContentNavigation
        :navigation="block.items as ContentNavigationItem[]"
        :aria-label="block.heading ? undefined : block.label"
        :aria-labelledby="block.heading ? `${id}-${index}` : undefined"
      />
    </div>
  </div>
</template>
