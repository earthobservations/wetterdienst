<script setup lang="ts">
const { t } = useI18n()
useHead({ title: () => t('climate.title') })
// a link to the page while it is shown (the search of the header) is a new visit, with the station of the link
const visit = useToolVisit()
</script>

<template>
  <div class="frame">
    <PageHeader share :title="t('climate.title')" :lede="t('climate.subtitle')" :about-label="t('climate.aboutButton')">
      <template #about>
        <ToolAbout tool="climate" />
      </template>
    </PageHeader>
    <!-- the tool itself is the browser's alone (GH-4668): the page, its title and its About are the server's -->
    <ClientOnly>
      <ClimateTool :key="visit" />
      <template #fallback>
        <ToolLoading />
      </template>
    </ClientOnly>
  </div>
</template>
