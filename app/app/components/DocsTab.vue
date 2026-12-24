<script setup lang="ts">
// One variant of the examples of `DocsTabs.vue`. Its first paragraph is its label, which is shown where there are no tabs.
const props = defineProps<{ name: string }>()
const uid = inject<string>('docs-tabs')
</script>

<template>
  <div :id="`${uid}-panel-${props.name}`" class="docs-tabpanel" role="tabpanel" :aria-labelledby="`${uid}-tab-${props.name}`" :data-tab="props.name" tabindex="0">
    <slot />
  </div>
</template>
