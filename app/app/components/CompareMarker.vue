<script setup lang="ts">
import type { MarkShape } from '~/utils/compare-marks'
import { markPath } from '~/utils/compare-marks'

// The mark of a side (GH-4871) as SVG, filled with what the element around it fills with
defineProps<{ shape: MarkShape, x: number, y: number, r: number }>()
</script>

<template>
  <circle v-if="shape === 'circle'" :cx="x" :cy="y" :r="r" />
  <rect v-else-if="shape === 'square'" :x="x - r" :y="y - r" :width="2 * r" :height="2 * r" />
  <path v-else :d="markPath(shape, x, y, r)" />
</template>
