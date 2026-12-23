<script setup lang="ts">
import type { ECharts } from 'echarts/core'
import type { ChartChoice, ChartPlan, ChartSplit } from '~/utils/query-chart'
import type { ColumnKind } from '~/utils/query-engine'
import { CHART_TYPES, MAX_LINES } from '~/utils/query-chart'
import { buildQueryChartOption, isThinned, rendererFor } from '~/utils/query-chart-option'

// The chart of the Query page's result (GH-4554): the lines, bars or points `planChart` made of it, drawn by ECharts as the Explorer's
// charts are (the same loader, loaded when a chart is first drawn, the same theme in light and dark), as SVG, or as canvas where there
// are many elements (GH-4664: every row is drawn, thinned to the width for lines and bars): nothing needs `eval`. A hover shows the
// values of the point under it in a tooltip, which Escape closes.
// It draws what it is given and fetches nothing. A result that is no chart says why in a line. The reader picks the column of the x axis,
// the number columns of the y axis and whether the other text columns split it; the pickers start on the automatic choice (`plan.choice`),
// and the page keeps what is picked for the result, which it takes back when a query has other columns.
const props = defineProps<{
  plan: ChartPlan
  /** The columns of the result, which the pickers choose among */
  columns: { name: string, kind: ColumnKind }[]
  /** The units of the parameters the query read, by name */
  units: Record<string, string>
  /** Whether the choice is the automatic one, which a button takes back to otherwise */
  automatic: boolean
}>()

const emit = defineEmits<{
  choose: [patch: Partial<ChartChoice>]
  reset: []
}>()

const { t } = useI18n()
const formatLanguage = useFormatLanguage()
const { theme } = useChartTheme()
const nf = computed(() => new Intl.NumberFormat(formatLanguage.value))

/** How long the width of the chart must stay the same before the chart follows it, ms */
const RESIZE_DELAY = 150

const root = ref<HTMLElement | null>(null)
const stage = ref<HTMLElement | null>(null)
const width = ref(0)
const failed = ref(false)
let chart: ECharts | null = null
let chartRenderer: 'svg' | 'canvas' | null = null
let observer: ResizeObserver | null = null
let resizing: ReturnType<typeof setTimeout> | undefined
let drawing = 0

const height = computed(() => width.value && width.value < 480 ? 300 : 380)
const option = computed(() => buildQueryChartOption(props.plan, { theme: theme.value, units: props.units, formatLanguage: formatLanguage.value, width: width.value, noValue: t('queryPage.chart.noValue') }))
/** More rows than pixels: what is drawn is each pixel column's lowest and highest value, and the chart says so */
const thinned = computed(() => isThinned(props.plan, width.value))

function measure() {
  const measured = root.value?.clientWidth ?? 0
  width.value = measured > 0 ? measured : 800
}

function dispose() {
  chart?.dispose()
  chart = null
  chartRenderer = null
}

// Escape closes the tooltip wherever the pointer or the focus is (WCAG 1.4.13)
// It listens before the others (capture), and a key that closed a tooltip says so: a tour around the chart ends at Escape (GH-5035)
function onKey(event: KeyboardEvent) {
  // a chart set aside with its tool (a tour shows another) is not on the screen, and takes no key
  if (event.key !== 'Escape' || !stage.value?.isConnected)
    return
  chart?.dispatchAction({ type: 'hideTip' })
  // ECharts leaves a tooltip that the pointer is in: it is hidden here, so that the next Escape is free again
  const tip = stage.value.querySelector('.qc-tip')?.parentElement
  if (tip && tip.style.visibility !== 'hidden' && tip.style.display !== 'none') {
    tip.style.visibility = 'hidden'
    event.preventDefault()
  }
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
    // many elements are drawn on canvas, which a chart that grows past the limit is made again for: an instance has the one renderer
    const renderer = rendererFor(current)
    if (!chart || chart.getDom() !== stage.value || chartRenderer !== renderer) {
      dispose()
      chart = echarts.init(stage.value, null, { renderer, width: width.value, height: height.value })
      chartRenderer = renderer
    }
    chart.resize({ width: width.value, height: height.value })
    chart.setOption(current, { notMerge: true })
    stage.value.querySelector('svg')?.setAttribute('viewBox', `0 0 ${width.value} ${height.value}`)
    stage.value.dataset.drawn = 'true'
    stage.value.dataset.chartKind = props.plan.kind === 'line' ? props.plan.mark : props.plan.kind
    stage.value.dataset.chartRenderer = renderer
    stage.value.dataset.chartThinned = String(thinned.value)
    stage.value.dataset.chartScheme = theme.value.dark ? 'dark' : 'light'
    failed.value = false
  }
  catch {
    failed.value = true
  }
}

// after the DOM is made: a chart that comes back from a reason has a stage that was not there when its option changed
watch([option, width, height], () => void draw(), { flush: 'post' })
onMounted(() => {
  document.addEventListener('keydown', onKey, true)
  measure()
  if (typeof ResizeObserver !== 'undefined' && root.value) {
    // a drag of the window ends before the chart is drawn again: the thinning and the drawing are of the width it stops at
    observer = new ResizeObserver(() => {
      clearTimeout(resizing)
      resizing = setTimeout(measure, RESIZE_DELAY)
    })
    observer.observe(root.value)
  }
  void draw()
})
onBeforeUnmount(() => {
  document.removeEventListener('keydown', onKey, true)
  drawing++
  observer?.disconnect()
  clearTimeout(resizing)
  dispose()
})

// -- what the reader can pick ------------------------------------------------------------------------------------------------

const xItems = computed(() => props.columns.map(column => ({ label: column.name, value: column.name })))
/** Any number column but the one on the x axis */
const yItems = computed(() => props.columns.filter(column => (column.kind === 'integer' || column.kind === 'number') && column.name !== props.plan.choice.x).map(column => ({ label: column.name, value: column.name })))
const typeItems = computed(() => CHART_TYPES.map(type => ({ label: t(`queryPage.chart.types.${type}`), value: type })))
/** The text columns beside the x axis, which split the chart (a line or a set of points for each value, the categories of bars joined) */
const texts = computed(() => props.columns.filter(column => column.kind === 'text' && column.name !== props.plan.choice.x).map(column => column.name))
const splitItems = computed(() => [
  { label: t('queryPage.chart.splitAll'), value: 'all' },
  ...texts.value.map(name => ({ label: name, value: `column:${name}` })),
  { label: t('queryPage.chart.splitNone'), value: 'none' },
])

/** What the chart is, in words, for whoever cannot see it: a figure's name, which is its text alternative */
const alt = computed(() => {
  const plan = props.plan
  if (plan.kind === 'line' && plan.mark === 'bar')
    return t('queryPage.chart.altBar', { category: plan.x.column, value: plan.y.join(', ') })
  if (plan.kind === 'line')
    return t('queryPage.chart.altLine', { x: plan.x.column, y: plan.y.join(', '), lines: plan.lines.length })
  if (plan.kind === 'bar')
    return t('queryPage.chart.altBar', { category: plan.category.join(', '), value: plan.series.map(item => item.column).join(', ') })
  if (plan.kind === 'scatter')
    return t('queryPage.chart.altScatter', { x: plan.x, y: plan.series.map(item => item.column).join(', ') })
  return ''
})

/** What is left out of the drawing, in a line: the rows not in hand, the lines or the bars over the cap, and the rows a pixel cannot show */
const notes = computed(() => {
  const plan = props.plan
  if (plan.kind === 'none')
    return []
  const found: string[] = []
  if (plan.rowsDrawn < plan.rowsTotal)
    found.push(t('queryPage.chart.cappedRows', { drawn: nf.value.format(plan.rowsDrawn), total: nf.value.format(plan.rowsTotal) }))
  if (thinned.value)
    found.push(t('queryPage.chart.thinned'))
  if (plan.columnsTotal > MAX_LINES)
    found.push(t('queryPage.chart.cappedColumns', { drawn: nf.value.format(MAX_LINES), total: nf.value.format(plan.columnsTotal) }))
  if (plan.kind === 'line' && plan.lines.length < plan.linesTotal)
    found.push(t('queryPage.chart.cappedLines', { drawn: nf.value.format(plan.lines.length), total: nf.value.format(plan.linesTotal) }))
  if (plan.kind === 'scatter' && plan.series.length < plan.seriesTotal)
    found.push(t('queryPage.chart.cappedLines', { drawn: nf.value.format(plan.series.length), total: nf.value.format(plan.seriesTotal) }))
  if (plan.kind === 'bar' && plan.categories.length < plan.categoriesTotal)
    found.push(t('queryPage.chart.cappedBars', { drawn: nf.value.format(plan.categories.length), total: nf.value.format(plan.categoriesTotal) }))
  return found
})
</script>

<template>
  <div ref="root" class="query-chart" data-testid="query-chart">
    <div v-if="columns.length > 1" class="query-chart-settings" role="group" :aria-label="t('queryPage.chart.settings')" data-testid="query-chart-settings">
      <UFormField :label="t('queryPage.chart.type')" class="min-w-0">
        <USelect :model-value="plan.choice.type" :items="typeItems" class="w-full" data-testid="query-chart-type" @update:model-value="emit('choose', { type: $event as ChartChoice['type'] })" />
      </UFormField>
      <UFormField :label="t('queryPage.chart.x')" class="min-w-0">
        <USelect :model-value="plan.choice.x" :items="xItems" class="w-full" data-testid="query-chart-x" @update:model-value="emit('choose', { x: String($event) })" />
      </UFormField>
      <UFormField :label="t('queryPage.chart.y')" class="min-w-0">
        <USelectMenu :model-value="plan.choice.y" :items="yItems" value-key="value" multiple :placeholder="t('queryPage.chart.yPlaceholder')" class="w-full min-w-0" data-testid="query-chart-y" @update:model-value="emit('choose', { y: ($event as string[]) })" />
      </UFormField>
      <UFormField v-if="texts.length" :label="t('queryPage.chart.split')" class="min-w-0">
        <USelect :model-value="plan.choice.split" :items="splitItems" class="w-full" data-testid="query-chart-split" @update:model-value="emit('choose', { split: $event as ChartSplit })" />
      </UFormField>
      <div v-if="!automatic" class="query-chart-options">
        <UButton :label="t('queryPage.chart.auto')" icon="i-ph-arrow-counter-clockwise" size="sm" color="neutral" variant="outline" data-testid="query-chart-reset" @click="emit('reset')" />
      </div>
    </div>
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
/* the tooltip: ECharts puts the box in the stage, and this is what is in it (the names and values are escaped text) */
.qc-tip {
  min-width: 8rem;
  max-width: 22rem;
  font-size: 0.8125rem;
  line-height: 1.25rem;
  color: var(--app-chart-text);
}
.qc-tip-title {
  margin-bottom: 0.125rem;
  font-weight: 700;
  color: var(--app-chart-text-strong);
}
.qc-tip-row {
  display: flex;
  align-items: baseline;
  gap: 0.5rem;
}
.qc-tip-swatch {
  width: 0.625rem;
  height: 0.625rem;
  flex-shrink: 0;
  align-self: center;
  border-radius: 9999px;
}
.qc-tip-name {
  min-width: 0;
  overflow-wrap: anywhere;
}
.qc-tip-value {
  margin-left: auto;
  padding-left: 0.75rem;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  color: var(--app-chart-text-strong);
}
.query-chart {
  min-width: 0;
  padding: 0.5rem 0.75rem 0.75rem;
}
.query-chart-stage {
  width: 100%;
  overflow: hidden;
}
.query-chart-stage svg,
.query-chart-stage canvas {
  max-width: 100%;
}
.query-chart-stage svg {
  height: auto;
}
.query-chart-settings {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 0.625rem 0.75rem;
  align-items: end;
  padding-bottom: 0.5rem;
}
@media (min-width: 40rem) {
  .query-chart-settings {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .query-chart-options {
    grid-column: 1 / -1;
  }
}
@media (min-width: 64rem) {
  .query-chart-settings {
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) minmax(0, 2fr) minmax(0, 1fr);
  }
}
.query-chart-options {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem 1rem;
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
