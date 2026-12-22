<script setup lang="ts">
// Shown in place of a map whose lazily loaded code could not be loaded, where the map shows no stations (the radar's, the design rainfall's point; `MapStationsNotLoaded` is
// the stations' map). Told as what it is (GH-4866): the radar and the design rainfall have no stations to be shown. The cause is a redeploy replacing the map's hashed chunk under an
// open tab, or a connection that was gone while the page was open, which only reloading the page mends.

// the loader's error, passed by defineAsyncComponent: declared so it is not set on the element
defineProps<{ error?: Error }>()

const { t } = useI18n()

function reloadPage() {
  // forced: the user's click, not a reload loop, which is what Nuxt's guard stops (see `MapStationsNotLoaded`)
  reloadNuxtApp({ force: true })
}
</script>

<template>
  <div class="flex flex-wrap items-center justify-center gap-3 p-4">
    <p role="alert" class="text-sm font-medium text-center text-red-600 dark:text-red-400">
      {{ t('map.notLoaded') }}
    </p>
    <UButton :label="t('common.reloadPage')" icon="i-ph-arrows-clockwise" size="sm" color="neutral" variant="outline" @click="reloadPage()" />
  </div>
</template>
