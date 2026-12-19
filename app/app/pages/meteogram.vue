<script setup lang="ts">
const { t } = useI18n()
useHead({ title: () => t('meteogram.title') })
</script>

<template>
  <div class="frame">
    <PageHeader share :title="t('meteogram.title')" :lede="t('meteogram.subtitle')" :about-label="t('meteogram.aboutButton')">
      <template #about>
        <ToolAbout tool="forecast" />
      </template>
    </PageHeader>
    <!-- the tool itself is the browser's alone (GH-4668): the page, its title and its About are the server's -->
    <ClientOnly>
      <MeteogramTool />
      <template #fallback>
        <ToolLoading />
      </template>
    </ClientOnly>
  </div>
</template>
