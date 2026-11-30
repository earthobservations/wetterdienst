<script setup lang="ts">
import type { ECharts } from 'echarts/core'
import type { ChartPlan } from '~/utils/query-chart'
import { buildQueryChartOption } from '~/utils/query-chart-option'

// The chart of the Query page's result (GH-4554): the lines, bars or points `planChart` made of it, drawn by ECharts as the Explorer's
// charts are (the same loader, loaded when a chart is first drawn, the same theme in light and dark), as SVG: nothing needs `eval`.
// It draws what it is given and fetches nothing. A result that is no chart says why in a line.
const props = defineProps<{
  plan: ChartPlan
  /** The units of the parameters the query read, by name */
  units: Record<string, string>
}>()

const { t } = useI18n()
const formatLanguage = useFormatLanguage()
const { theme } = useChartTheme()
const nf = computed(() => new Intl.NumberFormat(formatLanguage.value))

const root = ref<HTMLElement | null>(null)
const stage = ref<HTMLElement | null>(null)
const width = ref(0)
const failed = ref(false)
let chart: ECharts | null = null
let observer: ResizeObserver | null = null
let drawing = 0

const height = computed(() => width.value && width.value < 480 ? 300 : 380)
const option = computed(() => buildQueryChartOption(props.plan, { theme: theme.value, units: props.units, formatLanguage: formatLanguage.value }))

function measure() {
  const measured = root.value?.clientWidth ?? 0
  width.value = measured > 0 ? measured : 800
}

function dispose() {
  chart?.dispose()
  chart = null
}

async function draw() {
  const mine = ++drawing
  const current = option.value
  if (!current || !stage.value || !width.value) {
    dispose()
    return
  }
  try {
    const echarts = (await import('~/utils/echarts-loader')).loadEcharts()
    // the page may have changed under the await
    if (mine !== drawing || !stage.value)
      return
    if (!chart || chart.getDom() !== stage.value) {
      dispose()
      chart = echarts.init(stage.value, null, { renderer: 'svg', width: width.value, height: height.value })
    }
    chart.resize({ width: width.value, height: height.value })
    chart.setOption(current, { notMerge: true })
    stage.value.querySelector('svg')?.setAttribute('viewBox', `0 0 ${width.value} ${height.value}`)
    stage.value.dataset.drawn = 'true'
    stage.value.dataset.chartKind = props.plan.kind
    stage.value.dataset.chartScheme = theme.value.dark ? 'dark' : 'light'
    failed.value = false
  }
  catch {
    failed.value = true
  }
}

watch([option, width, height], () => void draw())
onMounted(() => {
  measure()
  if (typeof ResizeObserver !== 'undefined' && root.value) {
    observer = new ResizeObserver(() => measure())
    observer.observe(root.value)
  }
  void draw()
})
onBeforeUnmount(() => {
  drawing++
  observer?.disconnect()
  dispose()
})

/** What the chart is, in words, for whoever cannot see it: a figure's name, which is its text alternative */
const alt = computed(() => {
  const plan = props.plan
  if (plan.kind === 'line')
    return t('queryPage.chart.altLine', { x: plan.x.column, y: plan.y.join(', '), lines: plan.lines.length })
  if (plan.kind === 'bar')
    return t('queryPage.chart.altBar', { category: plan.category.join(', '), value: plan.value })
  if (plan.kind === 'scatter')
    return t('queryPage.chart.altScatter', { x: plan.x, y: plan.y })
  return ''
})

/** What is left out of the drawing, in a line: the rows, the lines or the bars that are over the cap */
const notes = computed(() => {
  const plan = props.plan
  if (plan.kind === 'none')
    return []
  const found: string[] = []
  if (plan.rowsDrawn < plan.rowsTotal)
    found.push(t('queryPage.chart.cappedRows', { drawn: nf.value.format(plan.rowsDrawn), total: nf.value.format(plan.rowsTotal) }))
  if (plan.kind === 'line' && plan.lines.length < plan.linesTotal)
    found.push(t('queryPage.chart.cappedLines', { drawn: nf.value.format(plan.lines.length), total: nf.value.format(plan.linesTotal) }))
  if (plan.kind === 'bar' && plan.categories.length < plan.categoriesTotal)
    found.push(t('queryPage.chart.cappedBars', { drawn: nf.value.format(plan.categories.length), total: nf.value.format(plan.categoriesTotal) }))
  return found
})
</script>

<template>
  <div ref="root" class="query-chart" data-testid="query-chart">
    <p v-if="plan.kind === 'none'" class="query-chart-none" role="status" data-testid="query-chart-none">
      <UIcon name="i-ph-chart-line" class="size-5 shrink-0" aria-hidden="true" />
      <span>{{ t(`queryPage.chart.none.${plan.reason}`) }}</span>
    </p>
    <template v-else>
      <div ref="stage" class="query-chart-stage" role="img" :aria-label="alt" :style="{ height: `${height}px` }" data-testid="query-chart-stage" />
      <p v-if="failed" class="query-chart-none" role="alert">
        <UIcon name="i-ph-warning" class="size-5 shrink-0" aria-hidden="true" />
        <span>{{ t('queryPage.chart.failed') }}</span>
      </p>
      <ul v-if="notes.length" class="query-chart-notes" data-testid="query-chart-notes">
        <li v-for="note in notes" :key="note">
          {{ note }}
        </li>
      </ul>
      <p class="query-chart-hint">
        {{ t('queryPage.chart.hint') }}
      </p>
    </template>
  </div>
</template>

<style>
.query-chart {
  min-width: 0;
  padding: 0.5rem 0.75rem 0.75rem;
}
.query-chart-stage {
  width: 100%;
  overflow: hidden;
}
.query-chart-stage svg {
  max-width: 100%;
  height: auto;
}
.query-chart-none {
  display: flex;
  align-items: flex-start;
  gap: 0.5rem;
  padding: 1rem 0;
  font-size: 0.9375rem;
  color: var(--ui-text);
}
.query-chart-notes,
.query-chart-hint {
  margin-top: 0.5rem;
  font-size: 0.8125rem;
  color: var(--ui-text-muted);
}
</style>
