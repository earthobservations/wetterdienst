<script setup lang="ts">
import type { SideLetter } from '~/utils/compare-link'
import { SIDE_MARKS } from '~/utils/compare-marks'

// The mark of a side of the comparison (GH-4826, GH-4871), drawn as the chart draws it: a line with the side's dashes and mark; a bar, solid for the first and hatched for
// the second, where two sides stand as bars; a mark on a stem where three or four stand as points. In the colours of the sides (`--compare-a` to `--compare-d`). It stands
// beside the name of the side in a chart's legend, the head of its column in the table, the heading of its picker and the short line above the table, so that a
// side looks the same wherever it is. The mark is a picture (`aria-hidden`): the text beside it, the letter and the name, is what is read. The shapes and the
// dashes tell the sides apart without colour.
const props = withDefaults(defineProps<{
  side: SideLetter
  /** A line with a mark (the lines of a chart, the table and the headings), a bar or a point on a stem (the legend of a chart of bars) */
  shape?: 'line' | 'bar' | 'point'
  /** The text beside the mark: a station's name, or a heading */
  name?: string
  /** Whether the letter of the side is written before the name */
  letter?: boolean
  /** A bar is hatched, as the second of two sides is, whatever its letter */
  hatched?: boolean
}>(), { shape: 'line', name: '', letter: true, hatched: false })

const mark = computed(() => SIDE_MARKS[props.side])
const patternId = useId()
</script>

<template>
  <span class="compare-key inline-flex min-w-0 items-center gap-1.5" :class="`compare-key-${side.toLowerCase()}`" :data-side="side">
    <svg class="compare-key-mark shrink-0" width="28" height="12" viewBox="0 0 28 12" aria-hidden="true" focusable="false">
      <template v-if="shape === 'line'">
        <line x1="1" y1="6" x2="27" y2="6" stroke-width="2" :stroke-dasharray="mark.dash" class="compare-key-line" />
        <g class="compare-key-fill">
          <CompareMarker :shape="mark.shape" :x="14" :y="6" :r="3.2" />
        </g>
      </template>
      <template v-else-if="shape === 'point'">
        <line x1="14" y1="6" x2="14" y2="12" stroke-width="1.5" class="compare-key-line" />
        <g class="compare-key-fill">
          <CompareMarker :shape="mark.shape" :x="14" :y="5" :r="3.6" />
        </g>
      </template>
      <template v-else>
        <defs>
          <pattern :id="patternId" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="5" height="5" class="compare-key-fill" fill-opacity="0.25" />
            <line x1="0" y1="0" x2="0" y2="5" class="compare-key-line" stroke-width="2.4" />
          </pattern>
        </defs>
        <rect v-if="!hatched" x="7" y="1" width="14" height="10" class="compare-key-fill" />
        <rect v-else x="7" y="1" width="14" height="10" :fill="`url(#${patternId})`" class="compare-key-line" stroke-width="1.2" />
      </template>
    </svg>
    <span class="min-w-0 break-words [overflow-wrap:anywhere]"><span v-if="letter" class="font-semibold">{{ side }}</span><template v-if="letter && name">{{ ' ' }}</template>{{ name }}</span>
  </span>
</template>

<style scoped>
.compare-key-a {
  --mark: var(--compare-a);
}
.compare-key-b {
  --mark: var(--compare-b);
}
.compare-key-c {
  --mark: var(--compare-c);
}
.compare-key-d {
  --mark: var(--compare-d);
}
.compare-key-line {
  stroke: var(--mark);
}
.compare-key-fill {
  fill: var(--mark);
}
/* the line of a hatched bar is the outline only: its fill is the pattern */
rect.compare-key-line {
  fill-opacity: 1;
}
</style>
