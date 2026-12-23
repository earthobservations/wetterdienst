<script setup lang="ts">
import type { RadarTourTool } from '~/utils/radar-tour'
import RadarTool from '~/components/RadarTool.vue'
import ToolTour from '~/components/ToolTour.vue'
import { RADAR_TOUR_EXAMPLE, radarTourSteps } from '~/utils/radar-tour'

// The tour of the Radar (GH-5035), as `ToolTour.vue` runs it
const emit = defineEmits<{ end: [] }>()

const { t } = useI18n()
const steps = (tool: () => RadarTourTool | null) => radarTourSteps(t, tool)
</script>

<template>
  <ToolTour :tool="RadarTool" :example="RADAR_TOUR_EXAMPLE" :steps="steps" @end="emit('end')" />
</template>
