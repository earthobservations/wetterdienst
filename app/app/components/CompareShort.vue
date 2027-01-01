<script setup lang="ts">
import type { SideLetter } from '~/utils/compare-link'
import { MIN_SHARED_YEARS } from '~/utils/compare-rollup'

// Why three or four sides give no figure, and the way out (GH-4871): a side with a short record takes the years away from all. Where taking one side away leaves
// enough, the one that leaves the most is named and a button takes it away.
defineProps<{
  /** The years all the sides have in common */
  shared: number
  /** The side to take away, and the years that are left without it; null where no single one is enough */
  best: { letter: SideLetter, name: string, shared: number } | null
  /** Whether counts of days of the stations have a figure all the same, so that only the estimated values have none */
  estimated: boolean
}>()

defineEmits<{ remove: [] }>()

const { t } = useI18n()
</script>

<template>
  <div class="flex flex-col items-start gap-2" data-testid="compare-short">
    <p class="text-sm text-toned">
      {{ best
        ? t(estimated ? 'compare.short.estimatedWithout' : 'compare.short.without', { min: MIN_SHARED_YEARS, shared, station: `${best.letter} (${best.name})`, count: best.shared })
        : t(estimated ? 'compare.short.estimatedNone' : 'compare.short.none', { min: MIN_SHARED_YEARS, shared }) }}
    </p>
    <UButton v-if="best" icon="i-ph-x" size="sm" color="primary" variant="outline" data-testid="compare-short-remove" @click="$emit('remove')">
      <span class="text-left">{{ t('compare.short.remove', { letter: best.letter, station: best.name }) }}</span>
    </UButton>
  </div>
</template>
