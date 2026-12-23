<script setup lang="ts">
const { t } = useI18n()
useHead({ title: () => t('explorer.title') })

// The tour (GH-5035): its button stands in the empty area of the tool, on a phone beside the link to the
// documentation, and once a place is chosen (and there is no empty area) as a link there on any window
const phone = usePhone()
const chosen = ref(false)
const { tour, start, end } = useTourStart(() => import('~/components/ExplorerTour.vue'))
</script>

<template>
  <div class="frame">
    <PageHeader share :title="t('explorer.title')" :lede="t('explorer.subtitle')" :about-label="t('explorer.aboutButton')">
      <template #about>
        <ToolAbout tool="explorer" />
      </template>
      <template #actions>
        <DocsLink :to="DOCS_PAGES.explorer" :label="t('explorer.docsLink')" />
        <ClientOnly>
          <UButton
            v-if="phone || chosen"
            :label="t('tour.start')"
            icon="i-ph-play"
            size="sm"
            :variant="phone && !chosen ? 'solid' : 'link'"
            :class="phone && !chosen ? '' : 'px-0'"
            data-testid="tour-start"
            @click="start"
          />
        </ClientOnly>
      </template>
    </PageHeader>
    <!-- the tool itself is the browser's alone (GH-4668): the page, its title and its About are the server's -->
    <ClientOnly>
      <!-- kept while the tour shows a copy of its own, so that the reader finds everything as it was -->
      <KeepAlive>
        <ExplorerTool v-if="!tour" @selection="chosen = $event" @tour="start" />
      </KeepAlive>
      <component :is="tour.component" v-if="tour" @end="end" />
      <template #fallback>
        <ToolLoading />
      </template>
    </ClientOnly>
  </div>
</template>
