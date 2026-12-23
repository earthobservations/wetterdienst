<script setup lang="ts">
import type { ExplorerTourTool } from '~/utils/explorer-tour'
import ExplorerTool from '~/components/ExplorerTool.vue'
import GuidedTour from '~/components/GuidedTour.vue'
import { EXPLORER_TOUR_EXAMPLE, explorerTourSteps } from '~/utils/explorer-tour'

// The tour of the Explorer (GH-5035). It shows the example in a copy of the tool of its own, while the reader's is set
// aside as it is (`pages/explorer.vue`): their selection, result and view are there when the tour ends, however it
// ends, and neither the address nor anything the app remembers is written. The page loads this when the tour is
// asked for, and not before.
const emit = defineEmits<{ end: [] }>()

const { t } = useI18n()
const phone = usePhone()
const twoColumns = useHydratedMediaQuery('(min-width: 72rem)')
const tool = ref<InstanceType<typeof ExplorerTool> & ExplorerTourTool | null>(null)
// another one is another copy of the tool, which asks for everything anew
const attempt = ref(0)
const steps = computed(() => explorerTourSteps(t, () => tool.value, () => phone.value, () => !twoColumns.value))

function retry() {
  // values that failed or are slow to come are asked for again, with the lists left as they are
  if (tool.value?.tourStatus.fetchFailure || tool.value?.tourStatus.pending) {
    tool.value.refetchValues()
    return
  }
  // a new copy asks for the lists that failed itself. The list of providers is shared with the reader's tool, which a
  // refresh that fails would leave without it
  attempt.value++
}
</script>

<template>
  <!-- the copy is for the tour alone: the page behind the hint -->
  <ExplorerTool :key="attempt" ref="tool" :example="EXPLORER_TOUR_EXAMPLE" :fetch-scope="`tour-${attempt}`" />
  <GuidedTour :steps="steps" @end="emit('end')" @retry="retry" />
</template>
