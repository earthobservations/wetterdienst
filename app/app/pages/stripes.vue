<script setup lang="ts">
const { t } = useI18n()
// The tour (GH-5035)
const chosen = ref(false)
const { tour, start, end } = useTourStart(() => import('~/components/StripesTour.vue'), { endsOnLink: true })
useHead({ title: () => t('stripes.title') })
</script>

<template>
  <div class="frame">
    <PageHeader share :title="t('stripes.title')" :lede="t('stripes.subtitle')" :about-label="t('stripes.aboutButton')">
      <template #about>
        <ToolAbout tool="stripes" />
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
        <StripesTool v-if="!tour" @selection="chosen = $event" @tour="start" />
      </KeepAlive>
      <component :is="tour.component" v-if="tour" @end="end" />
      <template #fallback>
        <ToolLoading />
      </template>
    </ClientOnly>
  </div>
</template>
