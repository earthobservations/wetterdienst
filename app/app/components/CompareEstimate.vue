<script setup lang="ts">
import type { EstimateFacts } from '~/utils/compare-estimate'
import { ESTIMATE_RADIUS_KM, nearbyStation, warnsOfHeights } from '~/utils/compare-estimate'
import { MIN_SHARED_YEARS } from '~/utils/compare-rollup'
import { formatNumber } from '~/utils/format'
import { formatDistance } from '~/utils/map-tool'

// What a side that is an estimate for a place says of it (GH-5424): that it is no measurement, what may make it wrong (the stations' heights, a station at the
// place itself, too few years) and the stations it was made from; where there is none, why, with the way back to the closest station.
const props = defineProps<{
  place: string
  /** What the answer says of the estimate; null until there is an answer */
  facts: EstimateFacts | null
  /** The years of the period asked for */
  years: number
}>()

defineEmits<{ useStation: [] }>()

const { t, locale } = useI18n()
const language = useFormatLanguage()
const listId = useId()
const metres = (value: number) => formatNumber(value, language.value, 0)
const nearby = computed(() => props.facts ? nearbyStation(props.facts.stations) : null)
</script>

<template>
  <div class="flex flex-col gap-2" data-testid="compare-estimate">
    <p v-if="facts?.tooMany" class="text-sm text-toned" role="status" data-testid="compare-estimate-too-many">
      {{ t('compare.estimate.tooMany', { place, count: facts.tooMany.count, maximum: facts.tooMany.maximum }) }}
    </p>
    <p v-else-if="facts?.empty" class="text-sm text-toned" role="status" data-testid="compare-no-estimate">
      {{ facts.leftOut ? t('compare.estimate.leftOut', { place }) : t('compare.estimate.none', { place, reach: ESTIMATE_RADIUS_KM }) }}
    </p>
    <p v-else class="text-sm text-muted" role="status">
      <UBadge color="warning" variant="subtle" size="md" class="me-1">
        {{ t('compare.estimate.badge') }}
      </UBadge>
      <!-- nothing is said to be calculated before there is an answer -->
      {{ t(facts ? 'compare.estimate.intro' : 'compare.estimate.pending', { place }) }}
    </p>
    <UButton v-if="facts?.empty" :label="t('compare.estimate.useStation')" size="md" color="neutral" variant="outline" class="self-start" data-testid="compare-estimate-back" @click="$emit('useStation')" />
    <template v-if="facts && !facts.empty">
      <p v-if="nearby" class="text-sm text-toned" data-testid="compare-estimate-nearby">
        {{ t('compare.estimate.nearbySide', { station: nearby.name, distance: formatDistance(nearby.distanceKm, locale), place }) }}
      </p>
      <p v-if="warnsOfHeights(facts.heights)" class="flex gap-2 text-sm text-toned" data-testid="compare-estimate-height">
        <UIcon name="i-ph-warning" class="mt-0.5 size-4 shrink-0 text-warning" aria-hidden="true" />
        <span>{{ t('compare.estimate.heightWarning', { low: metres(facts.heights![0]), high: metres(facts.heights![1]), place }) }}</span>
      </p>
      <p v-if="facts.completeYears < MIN_SHARED_YEARS" class="text-sm text-toned" data-testid="compare-estimate-partial">
        {{ t('compare.estimate.partial', { place, count: facts.completeYears, years, min: MIN_SHARED_YEARS }) }}
      </p>
      <details v-if="facts.stations.length" class="group text-sm" data-testid="compare-estimate-stations">
        <summary class="flex min-h-11 cursor-pointer list-none items-center gap-2 font-medium [&::-webkit-details-marker]:hidden">
          <UIcon name="i-ph-caret-right" class="size-4 shrink-0 group-open:rotate-90" aria-hidden="true" />
          {{ t('compare.estimate.stations', { count: facts.stations.length }) }}
        </summary>
        <ul :id="listId" class="flex max-h-64 flex-col divide-y divide-default overflow-y-auto" tabindex="0" :aria-label="t('compare.estimate.stationsLabel', { place })">
          <li v-for="station in facts.stations" :key="station.id" class="flex flex-col py-1">
            <span class="break-words font-medium">{{ station.name }}</span>
            <span class="tabular-nums text-muted">{{ formatDistance(station.distanceKm, locale) }}{{ station.elevation === null ? '' : `, ${metres(station.elevation)} m` }}, {{ t('compare.estimate.months', { count: station.months }) }}</span>
          </li>
        </ul>
      </details>
    </template>
  </div>
</template>
