<script setup lang="ts">
import type { HistoryTourTool } from '~/utils/history-tour'
import HistoryTool from '~/components/HistoryTool.vue'
import ToolTour from '~/components/ToolTour.vue'
import { HISTORY_TOUR_EXAMPLE, historyTourSteps } from '~/utils/history-tour'

// The tour of the History (GH-5035), as `ToolTour.vue` runs it
const emit = defineEmits<{ end: [] }>()

const { t } = useI18n()
const phone = usePhone()
const steps = (tool: () => HistoryTourTool | null) => historyTourSteps(t, tool, () => phone.value)
</script>

<template>
  <ToolTour :tool="HistoryTool" :example="HISTORY_TOUR_EXAMPLE" :steps="steps" @end="emit('end')" />
</template>
