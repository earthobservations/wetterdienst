<script setup lang="ts">
import type { ClimateScale } from '~/utils/climate-scale'
import { useElementSize } from '@vueuse/core'
import { linePath, yOf } from '~/utils/compare-chart'
import { formatNumber } from '~/utils/format'

// The climate chart of the twelve months (GH-4791): temperature on the left axis, precipitation on the right, as climate diagrams are drawn; both zeros are on
// one line and the gridlines serve both (`climate-scale.ts`). Precipitation is bars behind the temperature lines; the lines are told apart by marker and dash
// as well as colour, and the axes by their units.
const props = defineProps<{
  label: string
  /** January first, short and one letter */
  months: readonly string[]
  initials: readonly string[]
  max: readonly (number | null)[]
  mean: readonly (number | null)[]
  min: readonly (number | null)[]
  precipitation: readonly (number | null)[]
  meanName: string
  scale: ClimateScale
}>()

const { t } = useI18n()
const formatLanguage = useFormatLanguage()
const box = useTemplateRef<HTMLElement>('box')
const { width } = useElementSize(box, { width: 320, height: 0 })

const number = (value: number) => formatNumber(value, formatLanguage.value, 0)
const LEFT = 30
// room for the right axis' longest number: 1,400 mm at a very wet station is wider than 90 mm
const right = computed(() => Math.max(36, 10 + 7.5 * Math.max(...props.scale.ticks.map(tick => number(tick * props.scale.ratio).length))))
const MARGIN = { top: 34, bottom: 22 }
const PLOT = 300
const HEIGHT = MARGIN.top + PLOT + MARGIN.bottom
const plotWidth = computed(() => Math.max(120, width.value - LEFT - right.value))
const slot = computed(() => plotWidth.value / 12)
const centres = computed(() => props.months.map((_, index) => LEFT + (index + 0.5) * slot.value))
const names = computed(() => slot.value >= 34 ? props.months : props.initials)
const y = (value: number) => yOf(value, props.scale, MARGIN.top, PLOT)

const LINES = [
  { id: 'max', dash: undefined, mark: 'triangle' },
  { id: 'mean', dash: undefined, mark: 'circle' },
  { id: 'min', dash: '6 4', mark: 'square' },
] as const
const shownLines = computed(() => LINES.filter(line => props[line.id].some(value => value !== null)))
const lines = computed(() => shownLines.value.map(line => ({
  ...line,
  path: linePath(props[line.id], centres.value, y),
  points: props[line.id].map((value, index) => value === null ? null : { x: centres.value[index]!, y: y(value) }).filter(point => point !== null),
})))
const barWidth = computed(() => Math.max(4, Math.min(48, slot.value * 0.7)))
const bars = computed(() => props.precipitation.map((value, index) => {
  if (value === null)
    return null
  const top = y(value / props.scale.ratio)
  return { x: centres.value[index]! - barWidth.value / 2, y: top, height: Math.max(0, y(0) - top), value, index }
}).filter(bar => bar !== null))
const name = (id: 'max' | 'mean' | 'min') => id === 'mean' ? props.meanName : t(`climate.series.${id}`)
</script>

<template>
  <figure ref="box" class="climate-diagram m-0 w-full min-w-0 overflow-hidden">
    <figcaption class="mb-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm" aria-hidden="true">
      <span v-for="line in shownLines" :key="line.id" class="inline-flex items-center gap-1.5">
        <svg width="28" height="12" viewBox="0 0 28 12" :class="`cd-${line.id}`" class="shrink-0">
          <line x1="0" x2="28" y1="6" y2="6" class="cd-line" stroke-width="2.5" :stroke-dasharray="line.dash" />
          <g class="cd-mark"><CompareMarker :shape="line.mark" :x="14" :y="6" :r="4" /></g>
        </svg>
        {{ name(line.id) }}
      </span>
      <span v-if="bars.length" class="inline-flex items-center gap-1.5">
        <svg width="12" height="12" viewBox="0 0 12 12" class="shrink-0"><rect x="1" y="1" width="10" height="10" class="cd-rain" /></svg>
        {{ t('climate.series.precipitation') }}
      </span>
    </figcaption>
    <svg :width="width" :height="HEIGHT" :viewBox="`0 0 ${width} ${HEIGHT}`" role="img" :aria-label="shownLines.length ? `${label}. ${t('climate.axes')}` : label" class="block">
      <!-- the unit at the head of each axis; what it measures is said by the legend, and for a screen reader by the chart's name -->
      <text v-if="shownLines.length" :x="LEFT - 5" y="16" text-anchor="end" class="cd-axis-unit">°C</text>
      <text :x="width - right + 5" y="16" class="cd-axis-unit">mm</text>
      <g class="cd-grid">
        <line v-for="value in scale.ticks" :key="value" :x1="LEFT" :x2="width - right" :y1="y(value)" :y2="y(value)" :class="value === 0 ? 'cd-zero' : ''" />
      </g>
      <g v-if="shownLines.length" class="cd-text" text-anchor="end">
        <text v-for="value in scale.ticks" :key="value" :x="LEFT - 5" :y="y(value) + 4">{{ number(value) }}</text>
      </g>
      <g class="cd-text">
        <template v-for="value in scale.ticks" :key="value">
          <text v-if="value >= 0" :x="width - right + 5" :y="y(value) + 4">{{ number(value * scale.ratio) }}</text>
        </template>
      </g>
      <rect v-for="bar in bars" :key="bar.index" class="cd-rain" :x="bar.x" :y="bar.y" :width="barWidth" :height="bar.height">
        <title>{{ months[bar.index] }}: {{ number(bar.value) }} mm</title>
      </rect>
      <g v-for="line in lines" :key="line.id" :class="`cd-${line.id}`">
        <path :d="line.path" fill="none" class="cd-line" :stroke-width="line.id === 'mean' ? 2.5 : 2" :stroke-dasharray="line.dash" />
        <g class="cd-mark">
          <g v-for="point in line.points" :key="point.x">
            <CompareMarker :shape="line.mark" :x="point.x" :y="point.y" :r="4" />
          </g>
        </g>
      </g>
      <g class="cd-text" text-anchor="middle">
        <text v-for="(label_, index) in names" :key="index" :x="centres[index]" :y="HEIGHT - 6">{{ label_ }}</text>
      </g>
    </svg>
  </figure>
</template>

<style scoped>
.climate-diagram {
  --cd-max: #c2410c;
  --cd-min: #1d4ed8;
  --cd-mean: var(--ui-text-highlighted);
  --cd-rain: #0e7490;
}
:global(.dark .climate-diagram) {
  --cd-max: #fb8a4c;
  --cd-min: #7fb0ff;
  --cd-rain: #22a3bd;
}
.cd-max { --cd: var(--cd-max); }
.cd-mean { --cd: var(--cd-mean); }
.cd-min { --cd: var(--cd-min); }
.cd-line { stroke: var(--cd); }
.cd-mark { fill: var(--cd); }
/* the bars are pale with a full edge, so that a line over them is still read */
.cd-rain { fill: color-mix(in srgb, var(--cd-rain) 35%, transparent); stroke: var(--cd-rain); stroke-width: 1.2; }
.cd-grid line { stroke: var(--app-chart-grid); stroke-opacity: 0.45; }
.cd-grid line.cd-zero { stroke: var(--app-chart-zeroline); stroke-opacity: 1; }
.cd-text { fill: var(--app-chart-text-muted); font-size: 12px; font-variant-numeric: tabular-nums; }
.cd-axis-unit { fill: var(--app-chart-text-strong); font-size: 12px; font-weight: 600; }
</style>
