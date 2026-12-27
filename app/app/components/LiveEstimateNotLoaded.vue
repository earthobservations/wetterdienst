<script setup lang="ts">
// Shown in place of the map or the chart of the documentation's live example (GH-5175) whose lazily loaded code could not be loaded: a redeploy that
// replaced the hashed chunk under an open page, or a connection that was gone, which only reloading mends (as `MapNotLoaded.vue`, whose words are
// translated and speak of a map; the documentation is English, and this stands for a chart too).

// the loader's error, passed by defineAsyncComponent: declared so it is not set on the element
defineProps<{ error?: Error }>()

const WORDS = { message: 'This part of the example could not be loaded. The table below has its values.', reload: 'Reload the page' }

function reloadPage() {
  // forced: the reader's click, not a reload loop, which is what Nuxt's guard stops
  reloadNuxtApp({ force: true })
}
</script>

<template>
  <div class="flex h-full flex-col flex-wrap items-center justify-center gap-3 p-4">
    <p role="alert" class="text-sm font-medium text-center text-error">
      {{ WORDS.message }}
    </p>
    <UButton :label="WORDS.reload" icon="i-ph-arrows-clockwise" size="sm" color="neutral" variant="outline" @click="reloadPage()" />
  </div>
</template>
