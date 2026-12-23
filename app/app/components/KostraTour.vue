<script setup lang="ts">
import type { KostraTourTool } from '~/utils/kostra-tour'
import KostraTool from '~/components/KostraTool.vue'
import ToolTour from '~/components/ToolTour.vue'
import { KOSTRA_TOUR_EXAMPLE, kostraTourSteps } from '~/utils/kostra-tour'

// The tour of the Heavy rainfall (GH-5035), as `ToolTour.vue` runs it
const emit = defineEmits<{ end: [] }>()

const { t } = useI18n()
const steps = (tool: () => KostraTourTool | null) => kostraTourSteps(t, tool)
</script>

<template>
  <ToolTour :tool="KostraTool" :example="KOSTRA_TOUR_EXAMPLE" :steps="steps" @end="emit('end')" />
</template>
