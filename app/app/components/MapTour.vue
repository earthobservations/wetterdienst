<script setup lang="ts">
import type { MapTourTool } from '~/utils/map-tour'
import MapTool from '~/components/MapTool.vue'
import ToolTour from '~/components/ToolTour.vue'
import { MAP_TOUR_EXAMPLE, mapTourSteps } from '~/utils/map-tour'

// The tour of the Map (GH-5035), as `ToolTour.vue` runs it
const emit = defineEmits<{ end: [] }>()

const { t } = useI18n()
// as `MapTool.vue` puts the panel beside the map
const twoColumns = useHydratedMediaQuery('(min-width: 72rem)')
const steps = (tool: () => MapTourTool | null) => mapTourSteps(t, tool, () => !twoColumns.value)
</script>

<template>
  <ToolTour :tool="MapTool" :example="MAP_TOUR_EXAMPLE" :steps="steps" @end="emit('end')" />
</template>
