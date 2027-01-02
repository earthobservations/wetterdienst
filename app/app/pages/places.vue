<script setup lang="ts">
const { t } = useI18n()
useHead({ title: () => t('places.title') })
</script>

<template>
  <div class="frame">
    <PageHeader :title="t('places.title')" :lede="t('places.lede')" />
    <!-- the list is the browser's alone: the server knows none of it -->
    <ClientOnly>
      <PlacesTool />
      <template #fallback>
        <ToolLoading />
      </template>
    </ClientOnly>
  </div>
</template>
