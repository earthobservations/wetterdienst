<script setup lang="ts">
import type { SideLetter } from '~/utils/compare-link'
import { barOf, linePath, monthScale, tickDigits, yOf } from '~/utils/compare-chart'
import { SIDE_MARKS } from '~/utils/compare-marks'
import { formatNumber } from '~/utils/format'

// One small chart of the comparison (GH-4826, GH-4871): the twelve months of a measure, the sides beside each other. A line with a mark for each month for a mean (a
// temperature). For a total (rain, sunshine, days) bars where there are two sides, the first solid and the second hatched; with three or four, where bars get too thin to read on a
// phone, a mark on a stem for each side. Nothing rests on colour: each side has its own mark and dashes, and is named by its letter in the legend above the chart. A
// month with no figure is a gap and never a zero. The chart is a picture with a text alternative: the same values are in the table behind it (`ChartTable`), and a
// measure with no figure draws nothing and says so.
const props = defineProps<{
  /** The chart's accessible name: the measure and the unit, and what the chart shows */
  label: string
  kind: 'bars' | 'lines'
  /** The letter of each side, which gives it its colour, mark and dashes; a letter may be missing where a slot is empty */
  letters: readonly SideLetter[]
  /** By side, in the order of `letters`, the twelve months, January first; null where there is no figure */
  series: readonly (readonly (number | null)[])[]
  /** The initial letters of the months, January first */
  months: readonly string[]
  unit: string
}>()

const formatLanguage = useFormatLanguage()

const WIDTH = 340
const HEIGHT = 176
const MARGIN = { left: 40, right: 8, top: 10, bottom: 24 }
const plot = { width: WIDTH - MARGIN.left - MARGIN.right, height: HEIGHT - MARGIN.top - MARGIN.bottom }

const values = computed(() => props.series.flat())
const hasData = computed(() => values.value.some(value => value !== null))
const scale = computed(() => monthScale(values.value, props.kind === 'bars'))
const y = (value: number) => yOf(value, scale.value, MARGIN.top, plot.height)
/** The middle of each month's slot */
const centres = computed(() => props.months.map((_, index) => MARGIN.left + (index + 0.5) * (plot.width / 12)))
const slot = plot.width / 12
const barWidth = Math.max(2, slot * 0.34)
const digits = computed(() => tickDigits(scale.value))
const tick = (value: number) => formatNumber(value, formatLanguage.value, digits.value)

/** Each side's class, mark and dashes */
const styles = computed(() => props.letters.map((letter) => {
  return { name: `cc-${letter.toLowerCase()}`, ...SIDE_MARKS[letter] }
}))

const bars = computed(() => props.kind === 'bars' && props.series.length === 2
  ? props.series.flatMap((side, at) => side.map((value, index) => value === null
      ? null
      : { at, index, x: centres.value[index]! + (at === 0 ? -barWidth - 0.5 : 0.5), ...barOf(value, scale.value, MARGIN.top, plot.height) }).filter(bar => bar !== null))
  : [])
/** The marks of a chart of totals with more than two sides: each side's beside the others within the month, on a stem from the zero line */
const points = computed(() => props.kind === 'bars' && props.series.length > 2
  ? props.series.flatMap((side, at) => side.map((value, index) => value === null
      ? null
      : { at, index, x: centres.value[index]! + (at - (props.series.length - 1) / 2) * (slot * 0.23), y: y(value) }).filter(point => point !== null))
  : [])
const lines = computed(() => props.kind === 'lines'
  ? props.series.map((side, at) => ({ at, path: linePath(side, centres.value, y), points: side.map((value, index) => value === null ? null : { x: centres.value[index]!, y: y(value) }).filter(point => point !== null) }))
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
        <pattern :id="patternId" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)" :class="styles[1]?.name">
          <rect width="5" height="5" class="cc-mark" fill-opacity="0.25" />
          <line x1="0" y1="0" x2="0" y2="5" class="cc-line" stroke-width="2.4" />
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
        <g v-if="bars.length">
          <rect
            v-for="bar in bars" :key="`${bar.at}-${bar.index}`"
            :x="bar.x" :y="bar.y" :width="barWidth" :height="bar.height"
            :class="[styles[bar.at]!.name, bar.at === 0 ? 'cc-mark' : 'cc-line']"
            :fill="bar.at === 0 ? undefined : `url(#${patternId})`"
            stroke-width="1.2"
          />
        </g>
        <g v-else-if="points.length">
          <g v-for="point in points" :key="`${point.at}-${point.index}`" :class="styles[point.at]!.name" class="cc-point">
            <line :x1="point.x" :x2="point.x" :y1="y(0)" :y2="point.y" stroke-width="1" class="cc-line" />
            <g class="cc-mark">
              <CompareMarker :shape="styles[point.at]!.shape" :x="point.x" :y="point.y" :r="2.7" />
            </g>
          </g>
        </g>
        <g v-else>
          <g v-for="line in lines" :key="line.at" :class="styles[line.at]!.name">
            <path :d="line.path" fill="none" stroke-width="2" :stroke-dasharray="styles[line.at]!.dash" class="cc-line" />
            <g class="cc-mark">
              <CompareMarker v-for="(point, index) in line.points" :key="index" :shape="styles[line.at]!.shape" :x="point.x" :y="point.y" :r="3" />
            </g>
          </g>
        </g>
      </template>
    </svg>
  </figure>
</template>

<style scoped>
.compare-chart {
  font-family: inherit;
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
.cc-a {
  --cc: var(--compare-a);
}
.cc-b {
  --cc: var(--compare-b);
}
.cc-c {
  --cc: var(--compare-c);
}
.cc-d {
  --cc: var(--compare-d);
}
.cc-line {
  stroke: var(--cc);
}
.cc-mark {
  fill: var(--cc);
}
</style>
