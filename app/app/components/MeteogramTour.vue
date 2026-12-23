<script setup lang="ts">
import type { ForecastTourTool } from '~/utils/forecast-tour'
import MeteogramTool from '~/components/MeteogramTool.vue'
import ToolTour from '~/components/ToolTour.vue'
import { FORECAST_TOUR_EXAMPLE, forecastTourSteps } from '~/utils/forecast-tour'
import { formatRunTime } from '~/utils/format'

// The tour of the Forecast (GH-5035), as `ToolTour.vue` runs it
const emit = defineEmits<{ end: [] }>()

const { t, locale, localeProperties } = useI18n()
const runTime = (iso: string) => formatRunTime(iso, localeProperties.value.language ?? locale.value)
const phone = usePhone()
const steps = (tool: () => ForecastTourTool | null) => forecastTourSteps(t, tool, runTime, () => phone.value)
</script>

<template>
  <ToolTour :tool="MeteogramTool" :example="FORECAST_TOUR_EXAMPLE" :steps="steps" @end="emit('end')" />
</template>
