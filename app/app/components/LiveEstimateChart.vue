<script setup lang="ts">
import type { EChartsType } from 'echarts/core'
import type { LiveData, LiveRequest } from '~/utils/live-estimate'
import { useResizeObserver } from '@vueuse/core'
import { MarkLineComponent } from 'echarts/components'
import { onBeforeUnmount, onMounted, watch } from 'vue'
import { loadEcharts } from '~/utils/echarts-loader'
import { dayText, PARAMETER_LABELS, readingPoints, valueText } from '~/utils/live-estimate'
import { colorOf, pathOf } from '~/utils/live-estimate-marks'

// The chart of the live example of the documentation (GH-5175): for an interpolation the estimate against the stations' readings; for a
// summary the value of each day marked as the station it was taken from. A click picks the day, which the range input below picks for a keyboard.

const props = defineProps<{
  request: LiveRequest
  data: LiveData
  date: string
  /** The id of the station compared, whose readings alone are drawn against the estimate */
  compared?: string
}>()

const emit = defineEmits<{ select: [date: string] }>()

const root = useTemplateRef<HTMLElement>('root')
const { theme, isDark } = useChartTheme()
/** A phone's days are some 10 px apart: the marks are smaller there */
const narrow = () => (root.value?.clientWidth ?? 600) < 450
let chart: EChartsType | undefined

const dates = () => props.data.estimates.map(row => row.date)
const shortDay = (date: string) => dayText(date).replace(/ \d{4}$/, '')

function option() {
  const { data, request } = props
  const colors = theme.value
  const summary = request.mode === 'summary'
  const slotOf = (id: string) => data.stations.findIndex(station => station.id === id)
  const pointsOf = (readings: Record<string, number | null>) => {
    const values = dates().map(date => readings[date] ?? null)
    return summary ? readingPoints(values) : values
  }
  // a comparison has two lines: what the station measured, and the estimate without it
  const drawn = props.compared ? data.stations.filter(station => station.id === props.compared) : data.stations
  const stationSeries = drawn.map((station, slot) => ({
    name: station.name,
    type: 'line' as const,
    data: pointsOf(data.readings[station.id] ?? {}),
    symbol: `path://${pathOf(slot)}`,
    symbolSize: summary ? 0 : 7,
    // a summary's readings are the background to the value taken, which is drawn on top with the taken station's mark
    lineStyle: { width: summary ? 1 : 1.5, opacity: summary ? 0.5 : 0.9 },
    itemStyle: { color: colorOf(slot, isDark.value), opacity: summary ? 0.6 : 1 },
    // a summary's readings are bare lines, but for one with no neighbour, which no line would show
    showSymbol: true,
    showAllSymbol: true,
    z: 2,
  }))
  const estimate = {
    name: summary ? 'Summary' : 'Estimate',
    type: 'line' as const,
    data: data.estimates.map((row) => {
      if (!summary || row.value === null)
        return row.value
      const slot = slotOf(row.taken[0]!)
      return { value: row.value, symbol: `path://${pathOf(slot)}`, symbolSize: narrow() ? 8 : 11, itemStyle: { color: colorOf(slot, isDark.value), borderColor: colors.textStrong, borderWidth: 1 } }
    }),
    symbol: 'circle',
    symbolSize: summary ? (narrow() ? 8 : 11) : 6,
    showSymbol: true,
    // every day's mark, on a phone too: a summary's mark says which station the day's value is from
    showAllSymbol: true,
    lineStyle: { width: summary ? 1.5 : 3, color: colors.textStrong },
    itemStyle: { color: colors.textStrong },
    z: 5,
    markLine: {
      silent: true,
      symbol: 'none',
      label: { show: false },
      lineStyle: { color: colors.textMuted, type: 'dashed' as const, width: 1 },
      data: [{ xAxis: props.date }],
    },
  }
  return {
    animation: false,
    grid: { left: 8, right: 12, top: 28, bottom: 4, containLabel: true },
    xAxis: {
      type: 'category' as const,
      data: dates(),
      boundaryGap: false,
      axisLine: { lineStyle: { color: colors.axis } },
      axisLabel: { color: colors.textMuted, formatter: shortDay, hideOverlap: true },
    },
    yAxis: {
      type: 'value' as const,
      scale: request.parameter !== 'precipitation_amount',
      name: `${PARAMETER_LABELS[request.parameter]} (${data.unit})`,
      nameTextStyle: { color: colors.textMuted, align: 'left' as const },
      nameGap: 10,
      axisLabel: { color: colors.textMuted },
      splitLine: { lineStyle: { color: colors.grid, opacity: 0.4 } },
    },
    tooltip: {
      trigger: 'axis' as const,
      confine: true,
      // the pointer can move onto the box, which stays; Escape closes it (below), as the Query page's chart does (WCAG 1.4.13)
      className: 'live-estimate-tip',
      enterable: true,
      transitionDuration: 0,
      hideDelay: 150,
      backgroundColor: colors.paper,
      borderColor: colors.axis,
      textStyle: { color: colors.text, fontSize: 12 },
      formatter: (items: { dataIndex: number }[]) => {
        const row = data.estimates[items[0]!.dataIndex]
        if (!row)
          return ''
        // as text: the names are the provider's
        const box = document.createElement('div')
        const lines = [dayText(row.date), `${summary ? 'Summary' : 'Estimate'}: ${valueText(row.value, data.unit)}`]
        if (summary && row.taken[0])
          lines.push(`Taken from ${data.stations[slotOf(row.taken[0])]?.name}`)
        for (const station of drawn)
          lines.push(`${props.compared ? 'Measured' : station.name}: ${valueText(data.readings[station.id]?.[row.date], data.unit)}`)
        for (const line of lines) {
          const p = document.createElement('div')
          p.textContent = line
          box.appendChild(p)
        }
        return box
      },
    },
    series: [...stationSeries, estimate],
  }
}

function draw() {
  chart?.setOption(option(), true)
}

// Escape closes the tooltip wherever the pointer or the focus is, and a key that closed one says so
function onKey(event: KeyboardEvent) {
  if (event.key !== 'Escape')
    return
  chart?.dispatchAction({ type: 'hideTip' })
  // ECharts leaves a tooltip that the pointer is in: it is hidden here
  const tip = root.value?.querySelector<HTMLElement>('.live-estimate-tip')
  // (the box is in the page, empty, from the first drawing on: only one with content has been shown, and takes the key)
  if (tip?.childElementCount && tip.style.visibility !== 'hidden' && tip.style.display !== 'none') {
    tip.style.visibility = 'hidden'
    event.preventDefault()
  }
}

onMounted(() => {
  document.addEventListener('keydown', onKey, true)
  const echarts = loadEcharts()
  // the line at the chosen day, which no other chart of the app draws
  echarts.use([MarkLineComponent])
  chart = echarts.init(root.value!, undefined, { renderer: 'svg' })
  draw()
  chart.getZr().on('click', (event: { offsetX: number, offsetY: number }) => {
    const at = chart!.convertFromPixel({ gridIndex: 0 }, [event.offsetX, event.offsetY])?.[0]
    const date = typeof at === 'number' ? dates()[Math.round(at)] : undefined
    if (date)
      emit('select', date)
  })
})

useResizeObserver(root, () => {
  chart?.resize()
  draw()
})
onBeforeUnmount(() => {
  document.removeEventListener('keydown', onKey, true)
  chart?.dispose()
})
watch([() => props.data, () => props.date, theme], draw)
</script>

<template>
  <div
    ref="root"
    class="h-full w-full"
    role="img"
    :aria-label="`Chart of ${PARAMETER_LABELS[request.parameter].toLowerCase()} by day: the ${request.mode === 'summary' ? 'summary' : 'estimate'} and ${compared ? 'what the station left out measured' : 'the stations\' readings'}. The table below holds the values of the day shown.`"
  />
</template>
