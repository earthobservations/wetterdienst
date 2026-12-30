<script setup lang="ts">
// A bar chart of one series of an example of the API page (GH-5368), drawn with the app's ECharts. The same figures are in the table
// below it, which is what a screen reader reads; a bar of a group that is not complete is drawn hollow.
import type { ECharts } from 'echarts/core'

const props = defineProps<{ labels: string[], values: (number | null)[], unit: string, label: string, marked?: boolean[] }>()
const el = useTemplateRef<HTMLElement>('el')
const colorMode = useColorMode()
let chart: ECharts | null = null
let observer: ResizeObserver | null = null

async function draw() {
  const { loadEcharts } = await import('~/utils/echarts-loader')
  if (!el.value)
    return
  chart ??= loadEcharts().init(el.value, null, { renderer: 'svg' })
  const dark = colorMode.value === 'dark'
  const text = dark ? '#cbd5e1' : '#475569'
  const bar = dark ? '#60a5fa' : '#2563eb'
  chart.resize()
  chart.setOption({
    animation: false,
    grid: { left: 40, right: 8, top: 28, bottom: 28 },
    xAxis: { type: 'category', data: props.labels, axisLabel: { color: text } },
    yAxis: { type: 'value', name: props.unit, nameTextStyle: { color: text, align: 'left' }, axisLabel: { color: text }, splitLine: { lineStyle: { color: dark ? '#1e293b' : '#e2e8f0' } } },
    series: [{
      type: 'bar',
      data: props.values.map((value, index) => ({ value, itemStyle: props.marked?.[index] ? { color: 'transparent', borderColor: bar, borderWidth: 1.5, borderType: 'dashed' } : { color: bar } })),
    }],
  }, { notMerge: true })
}

onMounted(() => {
  observer = new ResizeObserver(() => void draw())
  observer.observe(el.value!)
})
watch([() => props.values, () => colorMode.value], () => void draw())
onBeforeUnmount(() => {
  observer?.disconnect()
  chart?.dispose()
})
</script>

<template>
  <div ref="el" class="h-52 w-full" role="img" :aria-label="label" />
</template>
