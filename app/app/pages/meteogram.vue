<script setup lang="ts">
const { t } = useI18n()
// The tour (GH-5035). The page is the app's most visited: the button moves nothing down, and nothing is loaded for it
const chosen = ref(false)
const phone = usePhone()
const { tour, start, end } = useTourStart(() => import('~/components/MeteogramTour.vue'), { endsOnLink: true })
useHead({ title: () => t('meteogram.title') })
// Back to the bare page is the empty tool; a link to a station the tool follows itself (GH-4853)
const visit = useToolVisit(query => !query.station && !query.lat)
</script>

<template>
  <div class="frame">
    <PageHeader share :title="t('meteogram.title')" :lede="t('meteogram.subtitle')" :about-label="t('meteogram.aboutButton')">
      <template #about>
        <ToolAbout tool="forecast" />
      </template>
      <!-- not on a phone, where an empty row of actions would still be a gap above the tool -->
      <template v-if="!phone" #actions>
        <ClientOnly>
          <TourStartButton place="header" still :chosen="chosen" @press="start" />
        </ClientOnly>
      </template>
      <template #corner>
        <ClientOnly>
          <TourStartButton place="corner" :chosen="chosen" @press="start" />
        </ClientOnly>
      </template>
    </PageHeader>
    <!-- the tool itself is the browser's alone (GH-4668): the page, its title and its About are the server's -->
    <ClientOnly>
      <!-- kept while the tour shows a copy of its own, so that the reader finds everything as it was -->
      <KeepAlive :max="1">
        <MeteogramTool v-if="!tour" :key="visit" @selection="chosen = $event" @tour="start" />
      </KeepAlive>
      <component :is="tour.component" v-if="tour" @end="end" />
      <template #fallback>
        <ToolLoading />
      </template>
    </ClientOnly>
  </div>
</template>
