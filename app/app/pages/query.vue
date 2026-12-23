<script setup lang="ts">
const { t } = useI18n()
// The tour (GH-5035)
const chosen = ref(false)
const { tour, start, end } = useTourStart(() => import('~/components/QueryTour.vue'))
useHead({ title: () => t('queryPage.title') })
</script>

<template>
  <div class="frame">
    <PageHeader :title="t('queryPage.title')" :lede="t('queryPage.subtitle')" :about-label="t('queryPage.aboutButton')">
      <template #about>
        <ToolAbout tool="query" />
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
        <QueryTool v-if="!tour" @selection="chosen = $event" @tour="start" />
      </KeepAlive>
      <component :is="tour.component" v-if="tour" @end="end" />
      <template #fallback>
        <ToolLoading />
      </template>
    </ClientOnly>
  </div>
</template>
