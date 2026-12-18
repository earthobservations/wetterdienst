<script setup lang="ts">
const { t } = useI18n()
useHead({ title: () => t('stripes.title') })
</script>

<template>
  <div class="frame">
    <PageHeader share :title="t('stripes.title')" :lede="t('stripes.subtitle')" :about-label="t('stripes.aboutButton')">
      <template #about>
        <ToolAbout tool="stripes" />
      </template>
    </PageHeader>
    <!-- the tool itself is the browser's alone (GH-4668): the page, its title and its About are the server's -->
    <ClientOnly>
      <StripesTool />
      <template #fallback>
        <ToolLoading />
      </template>
    </ClientOnly>
  </div>
</template>
