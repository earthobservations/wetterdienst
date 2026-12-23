<script setup lang="ts">
const { t } = useI18n()
// The tour (GH-5035)
const chosen = ref(false)
const { tour, start, end } = useTourStart(() => import('~/components/KostraTour.vue'))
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
      <template #actions>
        <ClientOnly>
          <TourStartButton place="header" :chosen="chosen" @press="start" />
        </ClientOnly>
      </template>
    </PageHeader>
    <!-- the tool itself is the browser's alone (GH-4668): the page, its title and its About are the server's -->
    <ClientOnly>
      <!-- kept while the tour shows a copy of its own, so that the reader finds everything as it was -->
      <KeepAlive>
        <KostraTool v-if="!tour" @selection="chosen = $event" @tour="start" />
      </KeepAlive>
      <component :is="tour.component" v-if="tour" @end="end" />
      <template #fallback>
        <ToolLoading />
      </template>
    </ClientOnly>
  </div>
</template>
