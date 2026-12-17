<script setup lang="ts">
import { barOf, linePath, monthScale, yOf } from '~/utils/compare-chart'
import { formatNumber } from '~/utils/format'

// One small chart of the comparison (GH-4826): the twelve months of a measure, side A and side B beside each other. Bars for a total (rain, sunshine, days) and a line with
// a mark for each month for a mean (a temperature). Nothing rests on colour: A is solid with round marks, B is hatched (bars) or dashed with square marks (lines), and the
// sides are named by their letters in the legend above the charts. A month with no figure is a gap and never a zero. The chart is a picture with a text alternative: the same
// values are in the table behind it (`ChartTable`), and a measure with no figure draws nothing and says so.
const props = defineProps<{
  /** The chart's accessible name: the measure and the unit, and what the chart shows */
  label: string
  kind: 'bars' | 'lines'
  /** The twelve months, January first; null where there is no figure */
  a: readonly (number | null)[]
  b: readonly (number | null)[]
  /** The initial letters of the months, January first */
  months: readonly string[]
  unit: string
}>()

const formatLanguage = useFormatLanguage()

const WIDTH = 340
const HEIGHT = 176
const MARGIN = { left: 40, right: 8, top: 10, bottom: 24 }
const plot = { width: WIDTH - MARGIN.left - MARGIN.right, height: HEIGHT - MARGIN.top - MARGIN.bottom }

const hasData = computed(() => [...props.a, ...props.b].some(value => value !== null))
const scale = computed(() => monthScale([...props.a, ...props.b], props.kind === 'bars'))
const y = (value: number) => yOf(value, scale.value, MARGIN.top, plot.height)
/** The middle of each month's slot */
const centres = computed(() => props.months.map((_, index) => MARGIN.left + (index + 0.5) * (plot.width / 12)))
const slot = computed(() => plot.width / 12)
const barWidth = computed(() => Math.max(2, slot.value * 0.34))
const digits = computed(() => scale.value.max - scale.value.min <= 5 ? 1 : 0)
const tick = (value: number) => formatNumber(value, formatLanguage.value, digits.value)

const bars = computed(() => props.kind === 'bars'
  ? (['a', 'b'] as const).flatMap(side => props[side].map((value, index) => value === null
      ? null
      : { side, index, x: centres.value[index]! + (side === 'a' ? -barWidth.value - 0.5 : 0.5), ...barOf(value, scale.value, MARGIN.top, plot.height) }).filter(bar => bar !== null))
  : [])
const lines = computed(() => props.kind === 'lines'
  ? (['a', 'b'] as const).map(side => ({ side, path: linePath(props[side], centres.value, y), points: props[side].map((value, index) => value === null ? null : { x: centres.value[index]!, y: y(value) }).filter(point => point !== null) }))
  : [])
/** The zero line, where the scale has one inside it (a temperature below zero) */
const zeroY = computed(() => scale.value.min < 0 && scale.value.max > 0 ? y(0) : null)

const patternId = useId()
</script>

<template>
  <figure class="m-0" data-testid="compare-chart">
    <svg
      :viewBox="`0 0 ${WIDTH} ${HEIGHT}`"
      class="compare-chart block h-auto w-full max-w-[26rem]"
      role="img"
      :aria-label="label"
      data-testid="compare-chart-svg"
    >
      <defs>
        <pattern :id="patternId" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <rect width="5" height="5" class="cc-b-fill" fill-opacity="0.25" />
          <line x1="0" y1="0" x2="0" y2="5" class="cc-b-stroke" stroke-width="2.4" />
        </pattern>
      </defs>
      <template v-if="hasData">
        <g class="cc-grid">
          <line v-for="value in scale.ticks" :key="value" :x1="MARGIN.left" :x2="WIDTH - MARGIN.right" :y1="y(value)" :y2="y(value)" />
        </g>
        <line v-if="zeroY !== null" :x1="MARGIN.left" :x2="WIDTH - MARGIN.right" :y1="zeroY" :y2="zeroY" class="cc-zero" />
        <g class="cc-text" text-anchor="end">
          <text v-for="value in scale.ticks" :key="value" :x="MARGIN.left - 5" :y="y(value) + 3.5">{{ tick(value) }}</text>
        </g>
        <g class="cc-text" text-anchor="middle">
          <text v-for="(name, index) in months" :key="index" :x="centres[index]" :y="HEIGHT - 7">{{ name }}</text>
        </g>
        <g v-if="kind === 'bars'">
          <rect
            v-for="bar in bars" :key="`${bar.side}${bar.index}`"
            :x="bar.x" :y="bar.y" :width="barWidth" :height="bar.height"
            :class="bar.side === 'a' ? 'cc-a-fill' : 'cc-b-bar'"
            :fill="bar.side === 'a' ? undefined : `url(#${patternId})`"
            stroke-width="1.2"
          />
        </g>
        <g v-else>
          <g v-for="line in lines" :key="line.side" :class="line.side === 'a' ? 'cc-a' : 'cc-b'">
            <path :d="line.path" fill="none" stroke-width="2" :stroke-dasharray="line.side === 'a' ? undefined : '5 3'" class="cc-line" />
            <template v-for="(point, index) in line.points" :key="index">
              <circle v-if="line.side === 'a'" :cx="point.x" :cy="point.y" r="3" class="cc-a-fill" />
              <rect v-else :x="point.x - 3" :y="point.y - 3" width="6" height="6" class="cc-b-fill" />
            </template>
          </g>
        </g>
      </template>
    </svg>
  </figure>
</template>

<style scoped>
.compare-chart {
  --cc-a: #3b82f6;
  --cc-b: #d97706;
  font-family: inherit;
}
:global(.dark .compare-chart) {
  --cc-b: #f59e0b;
}
.cc-grid line {
  stroke: var(--app-chart-grid);
  stroke-opacity: 0.45;
  stroke-width: 1;
}
.cc-zero {
  stroke: var(--app-chart-zeroline);
  stroke-width: 1.2;
}
.cc-text {
  fill: var(--app-chart-text-muted);
  font-size: 11px;
}
.cc-a .cc-line,
.cc-a-fill {
  stroke: var(--cc-a);
}
.cc-a-fill {
  fill: var(--cc-a);
}
.cc-b .cc-line,
.cc-b-stroke {
  stroke: var(--cc-b);
}
.cc-b-fill {
  fill: var(--cc-b);
}
.cc-b-bar {
  stroke: var(--cc-b);
}
@media (forced-colors: active) {
  .cc-a-fill,
  .cc-b-fill,
  .cc-b-bar {
    forced-color-adjust: none;
  }
}
</style>
