<script setup lang="ts">
const { t } = useI18n()
// The tour (GH-4791)
const chosen = ref(false)
const { tour, start, end } = useTourStart(() => import('~/components/ClimateTour.vue'), { endsOnLink: true })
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
      <template #actions>
        <ClientOnly>
          <TourStartButton place="header" :chosen="chosen" @press="start" />
        </ClientOnly>
      </template>
    </PageHeader>
    <!-- the tool itself is the browser's alone (GH-4668): the page, its title and its About are the server's -->
    <ClientOnly>
      <!-- kept while the tour shows a copy of its own, so that the reader finds everything as it was -->
      <KeepAlive :max="1">
        <ClimateTool v-if="!tour" :key="visit" @selection="chosen = $event" @tour="start" />
      </KeepAlive>
      <component :is="tour.component" v-if="tour" @end="end" />
      <template #fallback>
        <ToolLoading />
      </template>
    </ClientOnly>
  </div>
</template>
