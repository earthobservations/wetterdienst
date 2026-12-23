<script setup lang="ts">
import type { ExplorerTourTool } from '~/utils/explorer-tour'
import ExplorerTool from '~/components/ExplorerTool.vue'
import ToolTour from '~/components/ToolTour.vue'
import { EXPLORER_TOUR_EXAMPLE, explorerTourSteps } from '~/utils/explorer-tour'

// The tour of the Explorer (GH-5035), as `ToolTour.vue` runs it
const emit = defineEmits<{ end: [] }>()

const { t } = useI18n()
const phone = usePhone()
const twoColumns = useHydratedMediaQuery('(min-width: 72rem)')
const steps = (tool: () => ExplorerTourTool | null) => explorerTourSteps(t, tool, () => phone.value, () => !twoColumns.value)
</script>

<template>
  <ToolTour :tool="ExplorerTool" :example="EXPLORER_TOUR_EXAMPLE" :steps="steps" @end="emit('end')" />
</template>
