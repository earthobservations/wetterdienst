<script setup lang="ts">
const { t } = useI18n()
useHead({ title: () => t('compare.title') })
</script>

<template>
  <div class="frame">
    <PageHeader share :title="t('compare.title')" :lede="t('compare.subtitle')" />
    <!-- the tool itself is the browser's alone, as every tool is (GH-4668): the page, its title and its lede are the server's -->
    <ClientOnly>
      <CompareTool />
      <template #fallback>
        <ToolLoading />
      </template>
    </ClientOnly>
    <!-- how the figures are made: the page's text, which the server sends -->
    <section aria-labelledby="compare-method-title" class="page-body" data-width="read">
      <h2 id="compare-method-title" class="text-lg font-bold">
        {{ t('compare.method.title') }}
      </h2>
      <CompareMethod variant="inline" />
    </section>
  </div>
</template>
