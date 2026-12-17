<script setup lang="ts">
// The mark of a side of the comparison (GH-4826), drawn as the chart draws it: A a solid line with a round mark or a solid bar, B a dashed line with a square mark or
// a hatched bar, in the colours of the two sides (`--compare-a`, `--compare-b`). It stands beside the name of the side in a chart's legend, the head of its column in the
// table, the heading of its picker and the short line above the table, so that A and B look the same wherever they are. The mark is a picture (`aria-hidden`): the text
// beside it, the letter and the name, is what is read. In forced colours the colours are the system's and the shapes tell A from B.
withDefaults(defineProps<{
  side: 'A' | 'B'
  /** A line with a mark (the lines of a chart, the table and the headings) or a bar (the legend of a chart of bars) */
  shape?: 'line' | 'bar'
  /** The text beside the mark: a station's name, or a heading */
  name?: string
  /** Whether the letter of the side is written before the name */
  letter?: boolean
}>(), { shape: 'line', name: '', letter: true })

const patternId = useId()
</script>

<template>
  <span class="compare-key inline-flex min-w-0 items-center gap-1.5" :class="side === 'A' ? 'compare-key-a' : 'compare-key-b'" :data-side="side">
    <svg class="compare-key-mark shrink-0" width="28" height="12" viewBox="0 0 28 12" aria-hidden="true" focusable="false">
      <template v-if="shape === 'line'">
        <line x1="1" y1="6" x2="27" y2="6" stroke-width="2" :stroke-dasharray="side === 'B' ? '5 3' : undefined" class="compare-key-line" />
        <circle v-if="side === 'A'" cx="14" cy="6" r="3.2" class="compare-key-fill" />
        <rect v-else x="10.8" y="2.8" width="6.4" height="6.4" class="compare-key-fill" />
      </template>
      <template v-else>
        <defs>
          <pattern :id="patternId" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="5" height="5" class="compare-key-fill" fill-opacity="0.25" />
            <line x1="0" y1="0" x2="0" y2="5" class="compare-key-line" stroke-width="2.4" />
          </pattern>
        </defs>
        <rect v-if="side === 'A'" x="7" y="1" width="14" height="10" class="compare-key-fill" />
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
