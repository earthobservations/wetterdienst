<script setup lang="ts">
const { t } = useI18n()
// the title says which page this is: WCAG 2.4.2, and what a screen reader announces after a navigation
useHead({ title: () => t('settings.title') })
</script>

<template>
  <div class="frame">
    <PageHeader :title="t('settings.title')" :lede="t('settings.subtitle')" />
    <!-- the settings are the reader's own, kept in the browser: the page's head is the server's and the settings are the browser's alone (GH-4668) -->
    <ClientOnly>
      <SettingsBody />
      <template #fallback>
        <ToolLoading />
      </template>
    </ClientOnly>
  </div>
</template>
