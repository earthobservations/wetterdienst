<script setup lang="ts">
const { t } = useI18n()
useHead({ title: () => t('queryPage.title') })
</script>

<template>
  <div class="frame">
    <PageHeader :title="t('queryPage.title')" :lede="t('queryPage.subtitle')" :about-label="t('queryPage.aboutButton')">
      <template #about>
        <ToolAbout tool="query" />
      </template>
    </PageHeader>
    <!-- the tool itself is the browser's alone (GH-4668): the page, its title and its About are the server's -->
    <ClientOnly>
      <QueryTool />
      <template #fallback>
        <ToolLoading />
      </template>
    </ClientOnly>
  </div>
</template>
