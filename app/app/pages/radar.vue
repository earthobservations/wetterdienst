<script setup lang="ts">
const { t } = useI18n()
useHead({ title: () => t('radar.title') })
</script>

<template>
  <div class="frame">
    <PageHeader :title="t('radar.title')" :lede="t('radar.subtitle')" :about-label="t('radar.aboutButton')">
      <template #about>
        <ToolAbout tool="radar">
          <p class="text-sm" data-testid="radar-sources">
            {{ t('radar.aboutSources') }}
            <NuxtLink to="https://www.dwd.de/EN/ourservices/radar_products/radar_products.html" external target="_blank" rel="noopener" class="text-primary-700 dark:text-primary-500 underline hover:no-underline">
              {{ t('radar.aboutDwdLink') }}
            </NuxtLink>
          </p>
        </ToolAbout>
      </template>
    </PageHeader>
    <!-- the tool itself is the browser's alone (GH-4668): the page, its title and its About are the server's -->
    <ClientOnly>
      <RadarTool />
      <template #fallback>
        <ToolLoading />
      </template>
    </ClientOnly>
  </div>
</template>
