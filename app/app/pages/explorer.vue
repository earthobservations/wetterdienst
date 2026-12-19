<script setup lang="ts">
const { t } = useI18n()
useHead({ title: () => t('explorer.title') })
</script>

<template>
  <div class="frame">
    <PageHeader share :title="t('explorer.title')" :lede="t('explorer.subtitle')" :about-label="t('explorer.aboutButton')">
      <template #about>
        <ToolAbout tool="explorer" />
      </template>
      <template #actions>
        <DocsLink :to="DOCS_PAGES.explorer" :label="t('explorer.docsLink')" />
      </template>
    </PageHeader>
    <!-- the tool itself is the browser's alone (GH-4668): the page, its title and its About are the server's -->
    <ClientOnly>
      <ExplorerTool />
      <template #fallback>
        <ToolLoading />
      </template>
    </ClientOnly>
  </div>
</template>
