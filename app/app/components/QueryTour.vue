<script setup lang="ts">
import type { QueryTourTool } from '~/utils/query-tour'
import QueryTool from '~/components/QueryTool.vue'
import ToolTour from '~/components/ToolTour.vue'
import { QUERY_TOUR_EXAMPLE, queryTourSteps } from '~/utils/query-tour'

// The tour of the Query page (GH-5035), as `ToolTour.vue` runs it. The copy has a database of its own in the browser.
const emit = defineEmits<{ end: [] }>()

const { t } = useI18n()
const steps = (tool: () => QueryTourTool | null) => queryTourSteps(t, tool)
</script>

<template>
  <ToolTour :tool="QueryTool" :example="QUERY_TOUR_EXAMPLE" :steps="steps" @end="emit('end')" />
</template>
