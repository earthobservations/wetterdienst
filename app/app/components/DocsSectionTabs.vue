<script setup lang="ts">
// The four parts of the documentation in its header (GH-5029, `DocsHeader.vue`). The part the page is in is marked: the page itself
// (`page`) where it is the part's first, else the set it belongs to (`true`). The names are the documentation's, so English (`lang`).
const props = defineProps<{ sections: ReadonlyArray<{ key: string, label: string, to: string }>, current: string | null, path: string }>()
const { t } = useI18n()
const mark = (section: { key: string, to: string }) => section.to === props.path ? 'page' as const : section.key === props.current ? 'true' as const : undefined
</script>

<template>
  <nav :aria-label="t('common.documentation')">
    <ul class="docs-tabs" lang="en">
      <li v-for="section in sections" :key="section.key" class="flex">
        <NuxtLink :to="section.to" class="docs-tab" :aria-current="mark(section)">
          {{ section.label }}
        </NuxtLink>
      </li>
    </ul>
  </nav>
</template>
