<script setup lang="ts">
import type { StripesTourTool } from '~/utils/stripes-tour'
import StripesTool from '~/components/StripesTool.vue'
import ToolTour from '~/components/ToolTour.vue'
import { STRIPES_TOUR_EXAMPLE, stripesTourSteps } from '~/utils/stripes-tour'

// The tour of the Climate stripes (GH-5035), as `ToolTour.vue` runs it
const emit = defineEmits<{ end: [] }>()

const { t } = useI18n()
const steps = (tool: () => StripesTourTool | null) => stripesTourSteps(t, tool)
</script>

<template>
  <ToolTour :tool="StripesTool" :example="STRIPES_TOUR_EXAMPLE" :steps="steps" @end="emit('end')" />
</template>
