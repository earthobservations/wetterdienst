<script setup lang="ts">
import type { ThresholdYears } from '~/utils/climate-days'
import type { Reference } from '~/utils/climate-rules'
import { averageDays, THRESHOLDS } from '~/utils/climate-days'
import { yearsNeeded, yearsOfReference } from '~/utils/climate-rules'
import { formatNumber } from '~/utils/format'

// The days a year past each threshold (GH-4791): a chart a threshold, each with the average of the reference period, and one table of all.
const props = defineProps<{
  years: ThresholdYears
  reference: Reference
  /** The station's */
  latitude: number
  /** The provider did not deliver everything: what is missing is then no fact about the station */
  partial: boolean
}>()

const { t } = useI18n()
const formatLanguage = useFormatLanguage()

const span = computed(() => yearsOfReference(props.reference))
const referenceName = computed(() => props.reference === 'all' ? t('climate.wholeRecord') : props.reference.replace('-', '–'))

const shown = computed(() => THRESHOLDS.filter(({ id }) => props.years[id].length))
const panels = computed(() => shown.value.map(({ id }) => {
  const years = props.years[id]
  const chosen = averageDays(years, props.reference)
  const old = props.reference === '1961-1990' ? null : averageDays(years, '1961-1990').value
  const average = (period: string, days: number) => t('climate.averageDays', { period, days: formatNumber(days, formatLanguage.value, 1) })
  let text = ''
  if (chosen.value !== null)
    text = average(referenceName.value, chosen.value)
  else if (!props.partial)
    text = t('climate.noAverage', { period: referenceName.value, needed: yearsNeeded(props.reference), years: chosen.years })
  // a threshold no day of the record has passed is said in a sentence, not drawn as an empty grid; where files are missing it is no fact about the station
  const measured = years.filter(one => one.count !== null)
  // (the year still running lacks its days to come, which is no gap)
  const thisYear = new Date().getUTCFullYear()
  const none = !props.partial && measured.length && measured.every(one => !one.count)
    ? t(`climate.thresholds.${id}.${measured.length < years.length || measured.some(one => !one.complete && one.year < thisYear) ? 'noneMeasured' : 'none'}`, { count: measured.length }, measured.length)
    : null
  return { id, years, none, average: chosen.value, text: [text, old === null ? '' : average('1961–1990', old)].filter(Boolean).join(' · ') }
}))
// where every threshold is a sentence there are no bars to explain
const drawn = computed(() => panels.value.some(panel => !panel.none))

const gappy = computed(() => [...new Set(shown.value.flatMap(({ id }) => props.years[id].filter(one => !one.complete).map(one => one.year)))].sort((a, b) => a - b))
const gappyList = computed(() => gappy.value.length > 12 ? `${gappy.value.slice(0, 12).join(', ')} … (${gappy.value.length})` : gappy.value.join(', '))

const columns = computed(() => [t('climate.year'), ...shown.value.map(({ id }) => t(`climate.thresholds.${id}.short`))])
const rows = computed(() => {
  const byYear = new Map<number, string[]>()
  shown.value.forEach(({ id }, column) => {
    for (const one of props.years[id]) {
      const row = byYear.get(one.year) ?? Array.from({ length: shown.value.length }).fill('–') as string[]
      if (one.count !== null)
        row[column] = one.complete ? String(one.count) : t('climate.atLeast', { days: one.count })
      byYear.set(one.year, row)
    }
  })
  return [...byYear].sort(([a], [b]) => b - a).map(([year, cells]) => [String(year), ...cells])
})
</script>

<template>
  <p v-if="!shown.length && !partial" role="status" class="text-sm">
    {{ t('climate.noTemperature') }}
  </p>
  <template v-else-if="shown.length">
    <div>
      <h2 class="text-lg font-bold">
        {{ t('climate.daysTitle') }}
      </h2>
      <p v-if="drawn" class="text-sm text-muted">
        {{ t('climate.daysNote') }} {{ t('climate.tapHint') }}
      </p>
      <p v-if="latitude < 0" class="text-sm text-muted" data-testid="climate-southern">
        {{ t('climate.southern') }}
      </p>
    </div>
    <div class="grid grid-cols-1 gap-x-8 gap-y-6 lg:grid-cols-2">
      <section v-for="(panel, at) in panels" :key="panel.id" :data-tour="at === 0 ? 'climate-days' : undefined" :aria-labelledby="`climate-${panel.id}`" class="min-w-0">
        <h3 :id="`climate-${panel.id}`" class="font-semibold">
          {{ t(`climate.thresholds.${panel.id}.title`) }} <span class="text-sm font-normal text-muted">{{ t(`climate.thresholds.${panel.id}.rule`) }}</span>
        </h3>
        <p v-if="panel.none" class="text-sm">
          {{ panel.none }}
        </p>
        <p v-if="!panel.none" class="text-sm text-muted">
          {{ panel.text }}
        </p>
        <ClimateDayBars v-if="!panel.none" :label="[t(`climate.thresholds.${panel.id}.title`), panel.text].filter(Boolean).join('. ')" :years="panel.years" :average="panel.average" :span="span" />
      </section>
    </div>
    <p v-if="drawn && gappy.length" class="text-sm text-muted">
      {{ t('climate.daysIncomplete', { years: gappyList }) }}
    </p>
    <ChartTable :caption="t('climate.daysTitle')" :columns="columns" :rows="rows" />
  </template>
</template>
