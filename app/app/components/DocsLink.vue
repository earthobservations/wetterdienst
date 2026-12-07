<script setup lang="ts">
// The small link of a page of the app to its page in the documentation (GH-3419): the link style of the API page's
// MCP link (a link button with the book), now to a page of this app, so it opens in the same tab.
defineProps<{
  /** The page of the documentation, `/docs/...` */
  to: string
  label: string
}>()
</script>

<template>
  <UButton
    :to="to"
    size="sm"
    variant="link"
    icon="i-ph-book-open-text"
    class="px-0"
    data-testid="docs-link"
    data-print="hide"
  >
    {{ label }}
  </UButton>
</template>
