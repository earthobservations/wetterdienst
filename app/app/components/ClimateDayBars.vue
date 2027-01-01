<script setup lang="ts">
import type { DayYear } from '~/utils/climate-days'
import { useElementSize } from '@vueuse/core'
import { monthScale, yOf } from '~/utils/compare-chart'
import { formatNumber } from '~/utils/format'

// The days a year past one threshold (GH-4791): a bar a year, from zero. A year that lacks days is hollow, its number is "at least" what is counted, and it
// stays out of the average, which is a dashed line over the years of the reference. A year's number is read by a tap or by the arrow keys: the chart is a
// slider over the years, and the line under it says the year chosen. How that is done is said once above the charts, and to a screen reader with each of
// them.
const props = defineProps<{
  label: string
  /** Every year from the first to the last, in order */
  years: DayYear[]
  average: number | null
  /** The years the average is of, or null for the whole record */
  span: [number, number] | null
}>()

const { t } = useI18n()
const formatLanguage = useFormatLanguage()
const hintId = useId()
const box = useTemplateRef<HTMLElement>('box')
const { width } = useElementSize(box, { width: 640, height: 0 })

const MARGIN = { left: 28, right: 4, top: 8, bottom: 24 }
const PLOT = 110
const HEIGHT = MARGIN.top + PLOT + MARGIN.bottom
const first = computed(() => props.years[0]?.year ?? 0)
const last = computed(() => props.years.at(-1)?.year ?? 0)
const plotWidth = computed(() => Math.max(100, width.value - MARGIN.left - MARGIN.right))
const slot = computed(() => plotWidth.value / Math.max(1, props.years.length))
const x = (year: number) => MARGIN.left + (year - first.value) * slot.value
// whole days only: where a station has none of them, halves would read as a second 1
const scale = computed(() => {
  const full = monthScale(props.years.map(one => one.count), true, 3)
  return { ...full, ticks: full.ticks.filter(Number.isInteger) }
})
const y = (value: number) => yOf(value, scale.value, MARGIN.top, PLOT)
const barWidth = computed(() => Math.max(1, slot.value - (slot.value > 4 ? 1.5 : 0.4)))
const labelled = computed(() => {
  const step = [1, 2, 5, 10, 20, 25, 50].find(step => step * slot.value >= 44) ?? 50
  const years: number[] = []
  for (let year = Math.ceil(first.value / step) * step; year <= last.value; year += step)
    years.push(year)
  // a number that would be cut at the right edge is left out
  return years.filter(year => x(year) + barWidth.value / 2 <= width.value - 14)
})
// the year whose number is read, by its place in the list
const chosen = ref<number | null>(null)
watch(() => props.years, () => {
  chosen.value = null
})
const current = computed(() => chosen.value === null ? null : props.years[chosen.value] ?? null)
function say(one: DayYear): string {
  if (one.count === null)
    return t('climate.noData', { year: one.year })
  if (one.complete)
    return t('climate.yearDays', { year: one.year, count: one.count }, one.count)
  const text = t('climate.yearDaysAtLeast', { year: one.year, count: one.count }, one.count)
  return one.expected === null ? text : `${text} (${t('climate.daysMeasured', { searched: one.searched, expected: one.expected })})`
}
function point(event: PointerEvent) {
  const left = (event.currentTarget as Element).getBoundingClientRect().left
  const at = Math.floor((event.clientX - left - MARGIN.left) / slot.value)
  chosen.value = Math.max(0, Math.min(props.years.length - 1, at))
}
function key(event: KeyboardEvent) {
  const end = props.years.length - 1
  const from = chosen.value ?? end
  const to: Record<string, number> = { ArrowLeft: from - 1, ArrowDown: from - 1, ArrowRight: from + 1, ArrowUp: from + 1, PageDown: from - 10, PageUp: from + 10, Home: 0, End: end }
  const next = to[event.key]
  if (next === undefined || event.altKey || event.ctrlKey || event.metaKey)
    return
  event.preventDefault()
  chosen.value = Math.max(0, Math.min(end, next))
}
const line = computed(() => {
  if (props.average === null || !props.years.length)
    return null
  const [from, to] = props.span ?? [first.value, last.value]
  return { x1: x(Math.max(from, first.value)), x2: x(Math.min(to, last.value) + 1), y: y(props.average) }
})
</script>

<template>
  <div ref="box" class="climate-days w-full min-w-0 overflow-hidden">
    <svg
      :width="width" :height="HEIGHT" :viewBox="`0 0 ${width} ${HEIGHT}`" class="cy-chart block"
      role="slider" tabindex="0" :aria-label="label" :aria-describedby="hintId" :aria-valuemin="first" :aria-valuemax="last" :aria-valuenow="current?.year ?? last"
      :aria-valuetext="say(current ?? years[years.length - 1]!)"
      @pointerdown="point" @pointermove="point" @keydown="key" @focus="chosen ??= years.length - 1"
    >
      <g class="cy-grid">
        <line v-for="value in scale.ticks" :key="value" :x1="MARGIN.left" :x2="width - MARGIN.right" :y1="y(value)" :y2="y(value)" />
      </g>
      <g class="cy-text" text-anchor="end">
        <text v-for="value in scale.ticks" :key="value" :x="MARGIN.left - 5" :y="y(value) + 4">{{ formatNumber(value, formatLanguage, 0) }}</text>
      </g>
      <template v-for="one in years" :key="one.year">
        <rect
          v-if="one.count !== null"
          :x="x(one.year)" :y="y(one.count)" :width="barWidth" :height="Math.max(0, y(0) - y(one.count))"
          :class="one.complete ? 'cy-bar' : 'cy-open'"
        />
        <!-- a year with gaps is marked under the axis too: a hollow bar of few pixels, or of no days, would not be seen -->
        <path v-if="!one.complete" class="cy-flag" :d="`M${x(one.year) + barWidth / 2} ${y(0) + 2}l3 5h-6z`" />
      </template>
      <rect v-if="current" class="cy-cursor" :x="x(current.year) - 0.5" :y="MARGIN.top" :width="barWidth + 1" :height="PLOT" />
      <line v-if="line" class="cy-average" :x1="line.x1" :x2="line.x2" :y1="line.y" :y2="line.y" />
      <g class="cy-text" text-anchor="middle">
        <text v-for="year in labelled" :key="year" :x="x(year) + barWidth / 2" :y="HEIGHT - 3">{{ year }}</text>
      </g>
    </svg>
    <span :id="hintId" class="sr-only">{{ t('climate.tapHint') }}</span>
    <!-- the line is kept free before a year is chosen (two where a narrow screen wraps it), so that the charts below do not move when it fills -->
    <p class="min-h-10 text-sm font-semibold sm:min-h-5" aria-hidden="true" data-testid="climate-year-readout">
      {{ current ? say(current) : '' }}
    </p>
  </div>
</template>

<style scoped>
.cy-chart { touch-action: pan-y; cursor: crosshair; }
/* the ring is drawn inside the chart: the box around it hides what is outside */
.cy-chart:focus-visible { outline: 2px solid var(--ui-primary); outline-offset: -2px; }
.cy-cursor { fill: var(--ui-text-highlighted); fill-opacity: 0.2; stroke: var(--ui-text-highlighted); }
.cy-grid line { stroke: var(--app-chart-grid); stroke-opacity: 0.45; }
.cy-text { fill: var(--app-chart-text-muted); font-size: 11px; font-variant-numeric: tabular-nums; }
.cy-bar { fill: var(--ui-text-muted); }
.cy-open { fill: var(--ui-bg); stroke: var(--ui-text-muted); stroke-width: 1; }
.cy-flag { fill: var(--ui-text-highlighted); }
.cy-average { stroke: var(--ui-text-highlighted); stroke-width: 2; stroke-dasharray: 6 4; }
</style>
