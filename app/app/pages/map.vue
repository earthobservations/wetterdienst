<script setup lang="ts">
definePageMeta({ barsHide: false })

const { t } = useI18n()
const phone = usePhone()
// the head of the page above the map (the title and the ⓘ) is measured, so that the map fills what is left of the window: as it is, not
// rounded up, which would leave the map short of the tab bar by what the rounding adds (GH-4514)
const pageHeader = ref<{ $el: HTMLElement } | null>(null)
const { height: headHeight } = useElementSize(computed(() => pageHeader.value?.$el), undefined, { box: 'border-box' })
// The tour (GH-5035), whose button is a chip over the map
const { tour, start, end } = useTourStart(() => import('~/components/MapTour.vue'))
// A place picked in the header's search while the tour runs is a link to this page, which the tour's copy does not read:
// the tour ends, and the reader's map shows it. An entry of the history is what tells it from the map writing its address
const route = useRoute()
let entry: unknown
watch(tour, (now) => {
  if (now)
    entry = window.history.state?.position
})
watch(() => route.fullPath, () => {
  if (tour.value && window.history.state?.position !== entry)
    tour.value = null
})
useHead({ title: () => t('mapTool.title') })
</script>

<template>
  <div class="frame" :style="phone ? { '--map-head': `${headHeight}px` } : undefined">
    <PageHeader ref="pageHeader" share :title="t('mapTool.title')" :lede="t('mapTool.subtitle')" :about-label="t('mapTool.aboutButton')" compact>
      <template #about>
        <ToolAbout tool="map" />
      </template>
    </PageHeader>
    <!-- the tool itself is the browser's alone (GH-4668): the page, its title and its About are the server's -->
    <ClientOnly>
      <!-- kept while the tour shows a copy of its own, so that the reader finds everything as it was -->
      <KeepAlive>
        <MapTool v-if="!tour" @tour="start" />
      </KeepAlive>
      <component :is="tour.component" v-if="tour" @end="end" />
      <template #fallback>
        <ToolLoading />
      </template>
    </ClientOnly>
  </div>
</template>
