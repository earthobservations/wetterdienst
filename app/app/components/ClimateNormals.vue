<script setup lang="ts">
import type { ClimateMonths } from '~/utils/climate-model'
import type { Reference } from '~/utils/climate-rules'
import { normalsOf } from '~/utils/climate-model'
import { annualOf, yearsNeeded, yearsOfReference } from '~/utils/climate-rules'
import { climateScale } from '~/utils/climate-scale'
import { formatNumber } from '~/utils/format'

// The climate chart of a station and its figures (GH-4791): the normals of the months of a reference period.
const props = defineProps<{
  months: ClimateMonths
  /** The station's */
  name: string
  reference: Reference
  /** The provider did not deliver everything: what is missing is then no fact about the station */
  partial: boolean
}>()

const { t } = useI18n()
const formatLanguage = useFormatLanguage()

const monthName = (month: number, style: 'short' | 'long' | 'narrow') => new Intl.DateTimeFormat(formatLanguage.value, { month: style, timeZone: 'UTC' }).format(Date.UTC(2001, month - 1, 1))
const monthsShort = computed(() => Array.from({ length: 12 }, (_, index) => monthName(index + 1, 'short')))
const monthsNarrow = computed(() => Array.from({ length: 12 }, (_, index) => monthName(index + 1, 'narrow')))
const referenceName = computed(() => props.reference === 'all' ? t('climate.wholeRecord') : props.reference.replace('-', '–'))
const number = (value: number | null, digits: number) => value === null ? '–' : formatNumber(value, formatLanguage.value, digits)
const temperature = (value: number | null) => value === null ? '–' : `${number(value, 1)}\u00A0°C`
const precipitation = (value: number | null) => value === null ? '–' : `${number(value, 0)}\u00A0mm`

const span = computed(() => yearsOfReference(props.reference))
const recordYears = computed(() => Object.values(props.months.series).flatMap(months => months.filter(one => one.value !== null).map(one => one.year)))
const meanName = computed(() => t(props.months.method === 'midpoint' ? 'climate.series.midpoint' : 'climate.series.mean'))

const normals = computed(() => {
  const months = props.months
  const all = normalsOf(months, props.reference)
  const ids = ['min', 'mean', 'max', 'precipitation'] as const
  // the series the station has a complete month of at all: one it never had (a station that reads rain alone) is no gap of the reference
  const had = ids.filter(id => months.series[id].some(one => one.value !== null))
  const values = { min: all.min.map(one => one.value), mean: all.mean.map(one => one.value), max: all.max.map(one => one.value), precipitation: all.precipitation.map(one => one.value) }
  return {
    ...values,
    empty: !had.length,
    fewest: had.length ? Math.min(...had.flatMap(id => all[id].map(one => one.years))) : 0,
    annualMean: annualOf(values.mean, 'mean'),
    annualPrecipitation: annualOf(values.precipitation, 'sum'),
    missing: had.some(id => values[id].includes(null)),
    drawn: had.some(id => values[id].some(value => value !== null)),
  }
})
const normalRows = computed(() => {
  const now = normals.value
  const row = (name: string, max: number | null, mean: number | null, min: number | null, rain: number | null) => [name, number(max, 1), number(mean, 1), number(min, 1), number(rain, 0)]
  return [
    ...Array.from({ length: 12 }, (_, index) => row(monthName(index + 1, 'long'), now.max[index]!, now.mean[index]!, now.min[index]!, now.precipitation[index]!)),
    row(t('climate.year'), annualOf(now.max, 'mean'), now.annualMean, annualOf(now.min, 'mean'), now.annualPrecipitation),
  ]
})
const normalColumns = computed(() => [t('climate.month'), t('climate.columns.max'), t(props.months.method === 'midpoint' ? 'climate.columns.midpoint' : 'climate.columns.mean'), t('climate.columns.min'), t('climate.columns.precipitation')])
const scale = computed(() => climateScale([...normals.value.max, ...normals.value.mean, ...normals.value.min], normals.value.precipitation))
const hasTemperature = computed(() => [...normals.value.max, ...normals.value.mean, ...normals.value.min].some(value => value !== null))
const chartLabel = computed(() => t('climate.chartLabel', { name: props.name, period: referenceName.value }))
</script>

<template>
  <p v-if="normals.empty && !partial" role="status" data-example-result class="text-sm">
    {{ t('climate.nothing') }}
  </p>
  <template v-else-if="!normals.empty">
    <div>
      <h2 class="text-lg font-bold" data-example-result>
        {{ t('climate.chartTitle', { period: referenceName }) }}
      </h2>
      <p class="text-sm text-muted">
        {{ t('climate.annual', { temperature: temperature(normals.annualMean), precipitation: precipitation(normals.annualPrecipitation) }) }}
      </p>
    </div>
    <p v-if="normals.missing && !partial" role="status" class="text-sm">
      {{ t(span ? 'climate.tooFew' : 'climate.tooFewAll', { needed: yearsNeeded(reference), years: normals.fewest }) }}
    </p>
    <ClimateDiagram
      v-if="normals.drawn" data-tour="climate-chart" :label="chartLabel" :months="monthsShort" :initials="monthsNarrow" :max="normals.max" :mean="normals.mean" :min="normals.min"
      :precipitation="normals.precipitation" :mean-name="meanName" :scale="scale"
    />
    <div class="flex flex-col gap-1 text-sm text-muted">
      <p v-if="normals.drawn && hasTemperature" data-testid="climate-scale">
        {{ t(scale.ratio === 2 ? 'climate.scaleUsual' : 'climate.scaleWet', { mm: scale.ratio * 10 }) }}
      </p>
      <p v-if="!partial">
        {{ span ? t('climate.normalNote', { period: referenceName, needed: yearsNeeded(reference), fewest: normals.fewest }) : t('climate.allNote', { from: Math.min(...recordYears), to: Math.max(...recordYears) }) }}
      </p>
      <p v-if="months.method === 'midpoint'">
        {{ t('climate.midpointNote') }}
      </p>
    </div>
    <ChartTable :caption="chartLabel" :columns="normalColumns" :rows="normalRows" />
  </template>
</template>
