<script setup lang="ts">
const { t } = useI18n()
useHead({ title: () => t('kostra.title') })
</script>

<template>
  <div class="frame">
    <PageHeader share :title="t('kostra.title')" :lede="t('kostra.subtitle')" :about-label="t('kostra.aboutButton')">
      <template #about>
        <ToolAbout tool="kostra">
          <p class="text-sm" data-testid="kostra-sources">
            {{ t('kostra.aboutSources') }}
            <NuxtLink to="https://www.dwd.de/DE/leistungen/kostra_dwd_rasterdaten/kostra_dwd_rasterdaten.html" external target="_blank" rel="noopener" class="text-primary-700 dark:text-primary-500 underline hover:no-underline">
              {{ t('kostra.aboutDwdLink') }}
            </NuxtLink>
          </p>
        </ToolAbout>
      </template>
    </PageHeader>
    <!-- the tool itself is the browser's alone (GH-4668): the page, its title and its About are the server's -->
    <ClientOnly>
      <KostraTool />
      <template #fallback>
        <ToolLoading />
      </template>
    </ClientOnly>
  </div>
</template>
