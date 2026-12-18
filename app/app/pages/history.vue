<script setup lang="ts">
const { t } = useI18n()
useHead({ title: () => t('history.title') })
</script>

<template>
  <div class="frame">
    <PageHeader share :title="t('history.title')" :lede="t('history.subtitle')" :about-label="t('history.aboutButton')">
      <template #about>
        <ToolAbout tool="history" />
      </template>
    </PageHeader>
    <!-- the tool itself is the browser's alone (GH-4668): the page, its title and its About are the server's -->
    <ClientOnly>
      <HistoryTool />
      <template #fallback>
        <ToolLoading />
      </template>
    </ClientOnly>
  </div>
</template>
