<script setup lang="ts">
import type { ClimateTourTool } from '~/utils/climate-tour'
import ClimateTool from '~/components/ClimateTool.vue'
import ToolTour from '~/components/ToolTour.vue'
import { CLIMATE_TOUR_EXAMPLE, climateTourSteps } from '~/utils/climate-tour'

// The tour of the climate of a place (GH-4791), as `ToolTour.vue` runs it
const emit = defineEmits<{ end: [] }>()

const { t } = useI18n()
const steps = (tool: () => ClimateTourTool | null) => climateTourSteps(t, tool)
</script>

<template>
  <ToolTour :tool="ClimateTool" :example="CLIMATE_TOUR_EXAMPLE" :steps="steps" @end="emit('end')" />
</template>
