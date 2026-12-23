<script setup lang="ts">
/**
 * The forecast chart (GH-4059): the panels on one time axis, drawn by Apache ECharts as SVG, at a fixed height for each
 * panel and a fixed width for each hour, so that the screen and the way it is held never change its shape. A narrow
 * screen shows part of the forecast and the rest is a scroll away, with the axes in view; a wide one shows more.
 *
 * The chart is as wide as the screen gives it and stays in place while a strip of the forecast's length scrolls
 * under it: the scroll moves the chart's window of time (`utils/meteogram-geometry.ts`), and a zoom, a pinch, a
 * dragged box, the keys and the buttons move the same window, so the axes are always in view and the scroll bar,
 * the touch scroll and the arrow keys are the browser's own.
 *
 * The readout (what a tooltip would be) is an element of this component and not the library's: a pointer can move
 * onto it, it stays until the pointer or the focus leaves, and Escape closes it (WCAG 1.4.13).
 */
import type { ECharts } from 'echarts/core'
import type { PanelToggle, ReadoutSide, TimeWindow } from '~/utils/meteogram-geometry'
import type { MeteogramModel, ReadoutSeries, SunLibrary } from '~/utils/meteogram-model'
import type { SeriesMap } from '~/utils/meteogram-series'
import type { MeteogramUnits } from '~/utils/meteogram-units'
import { DateTime } from 'luxon'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { formatDayMonth, formatNumber, hourFormatter, weekdayShort } from '~/utils/format'
import { findNearestIndex } from '~/utils/meteogram'
import { meteogramFrame, meteogramOption, meteogramWindow } from '~/utils/meteogram-chart'
import { clampWindow, HOUR_MS, MIN_SPAN_HOURS, panWindow, readoutMaxHeight, readoutPlacement, readoutTop, revealInstant, scrollStrip, toggleOf, windowFromScroll, zoomWindow } from '~/utils/meteogram-geometry'
import { buildMeteogramModel, readoutHours, readoutValue } from '~/utils/meteogram-model'
import { toneColor } from '~/utils/meteogram-option'
import { THUNDER_LEVELS } from '~/utils/meteogram-thunder'
import { withUnit } from '~/utils/units'
import { yrSymbolFor, yrSymbolUrl } from '~/utils/weather-symbols'

const props = defineProps<{
  series: SeriesMap
  panels: Record<PanelToggle, boolean>
  /** the hours of the run that are shown, from its start; null for all of it */
  horizonHours: number | null
  /** the station's time zone */
  zone: string
  stationCoords?: { latitude: number | null, longitude: number | null } | null
  units: MeteogramUnits
  /** the figure's name, and the element that describes it */
  label: string
  describedBy?: string
  widget?: boolean
}>()

const { t, locale } = useI18n()
const formatLanguage = useFormatLanguage()
const { theme } = useChartTheme()

const rootEl = ref<HTMLElement | null>(null)
const scrollerEl = ref<HTMLElement | null>(null)
const stageEl = ref<HTMLElement | null>(null)
const chartEl = ref<HTMLElement | null>(null)
const readoutEl = ref<HTMLElement | null>(null)
const noticeEl = useTemplateRef<HTMLElement>('chartNotice')

// the hour the crosshair stands at, and whether it was the pointer or a key that put it there
const cursor = ref<number | null>(null)
const cursorSource = ref<'pointer' | 'keyboard' | 'touch'>('pointer')
// the side of the chart the readout is docked at, which a pointer's hour does not change while the crosshair is clear of it
const readoutSide = ref<ReadoutSide | null>(null)
const dismissed = ref(false)
const announcement = ref('')
// the line of now moves on a minute at a time
const now = ref<number | null>(Date.now())

const hintId = useId()
const readoutId = useId()
const readoutTimeId = useId()

// -- what is drawn ------------------------------------------------------------------------------------------------

// loaded when the chart is first drawn, as the chart's code is
const sun = shallowRef<SunLibrary | null>(null)

// primitives, not the object the page hands over afresh with each of its renders: the chart is drawn again only for a change
const latitude = computed(() => props.stationCoords?.latitude ?? null)
const longitude = computed(() => props.stationCoords?.longitude ?? null)

const model = computed<MeteogramModel | null>(() => buildMeteogramModel({
  series: props.series,
  panels: props.panels,
  horizonHours: props.horizonHours,
  zone: props.zone,
  language: formatLanguage.value,
  coords: { latitude: latitude.value, longitude: longitude.value },
  sun: sun.value,
  units: props.units,
  t,
}))
// whether the chart draws the snow panel, whose source is named under it
const snowShown = computed(() => !!model.value?.panels.some(panel => toggleOf(panel) === 'snow'))
// the legend of the thunderstorm band, where the chart draws one: what it shows, from what probability, and where the shade and the height step up
const thunderLegend = computed(() => {
  if (!model.value?.thunder)
    return ''
  const probability = (percent: number) => withUnit(formatNumber(props.units.shown('fraction', percent), locale.value, props.units.digits('fraction')), props.units.unitOf('fraction'))
  return t('meteogram.chart.thunderLegend', { low: probability(THUNDER_LEVELS[0]), mid: probability(THUNDER_LEVELS[1]), high: probability(THUNDER_LEVELS[2]) })
})
// -- the size: fixed panel heights, a fixed width for the hour ----------------------------------------------------

// what the screen gives the chart, in px; the width of a window that has none to measure (a test's) is a desktop's
const availablePx = ref(0)
function measure() {
  const width = rootEl.value?.clientWidth ?? 0
  availablePx.value = width > 0 ? width : 800
}

// the frame the chart is drawn in, which `utils/meteogram-chart.ts` works out for the page and for the image route alike (`/meteogram.svg`, GH-4583)
const frame = computed(() => meteogramFrame(model.value, locale.value, availablePx.value))
const bounds = computed<TimeWindow | null>(() => frame.value.bounds)
const layout = computed(() => frame.value.layout)
const gutterLeft = computed(() => frame.value.gutterLeft)
const plotPx = computed(() => frame.value.plotPx)
const outerPx = computed(() => frame.value.outerPx)
const defaultPxPerHour = computed(() => frame.value.defaultPxPerHour)

// -- the window of time the chart shows ---------------------------------------------------------------------------

// where it starts, and how wide an hour is in it: null for the first hour and the fixed spacing, which a reset goes back to
const startMs = ref<number | null>(null)
const pxPerHour = ref<number | null>(null)

const win = computed<TimeWindow>(() => meteogramWindow(frame.value, startMs.value, pxPerHour.value))

function applyWindow(next: TimeWindow) {
  const b = bounds.value
  if (!b)
    return
  const clamped = clampWindow(next, b)
  const px = (plotPx.value * HOUR_MS) / Math.max(1, clamped.end - clamped.start)
  startMs.value = clamped.start
  pxPerHour.value = Math.abs(px - defaultPxPerHour.value) < 0.01 ? null : px
}

function resetZoom() {
  startMs.value = null
  pxPerHour.value = null
  dismissed.value = false
}
/** One step of the zoom buttons and keys: a third more or less of the hours across the plot */
const ZOOM_STEP = 1.5
function anchorOf(): number {
  return cursor.value ?? (win.value.start + win.value.end) / 2
}
function zoomIn() {
  if (bounds.value)
    applyWindow(zoomWindow(win.value, 1 / ZOOM_STEP, anchorOf(), bounds.value))
}
function zoomOut() {
  if (bounds.value)
    applyWindow(zoomWindow(win.value, ZOOM_STEP, anchorOf(), bounds.value))
}
/** Moves the window by `fraction` of its width */
function shift(fraction: number) {
  if (bounds.value)
    applyWindow(panWindow(win.value, (win.value.end - win.value.start) * fraction, bounds.value))
}
const atStart = computed(() => !bounds.value || win.value.start <= bounds.value.start)
const atEnd = computed(() => !bounds.value || win.value.end >= bounds.value.end)
const atMaxZoom = computed(() => (win.value.end - win.value.start) / HOUR_MS <= MIN_SPAN_HOURS)
const atMinZoom = computed(() => !bounds.value || win.value.end - win.value.start >= bounds.value.end - bounds.value.start)

// a new forecast, or another horizon, starts the chart over
watch(bounds, (next, previous) => {
  if (!previous || !next || previous.start !== next.start || previous.end !== next.end) {
    startMs.value = null
    pxPerHour.value = null
    cursor.value = null
  }
})

// -- the strip that scrolls ---------------------------------------------------------------------------------------

const strip = computed(() => bounds.value ? scrollStrip(win.value, bounds.value, plotPx.value, outerPx.value) : { width: 0, left: 0 })

// one move of the window for each frame, whatever the number of scroll events that came since the last
let scrollFrame = 0
function onScroll() {
  if (scrollFrame)
    return
  scrollFrame = requestAnimationFrame(() => {
    scrollFrame = 0
    const scroller = scrollerEl.value
    const b = bounds.value
    if (!scroller || !b || Math.abs(scroller.scrollLeft - strip.value.left) <= 1)
      return
    // a scroll of the reader's: the window follows
    const span = win.value.end - win.value.start
    startMs.value = windowFromScroll(scroller.scrollLeft, span, b, plotPx.value).start
  })
}

// the window moved by anything else: the strip follows
watch(strip, async (next) => {
  await nextTick()
  const scroller = scrollerEl.value
  if (scroller && Math.abs(scroller.scrollLeft - next.left) > 1)
    scroller.scrollLeft = next.left
}, { flush: 'post' })

// -- the readout --------------------------------------------------------------------------------------------------

function timeAtX(x: number): number {
  const w = win.value
  return w.start + ((x - gutterLeft.value) / Math.max(1, plotPx.value)) * (w.end - w.start)
}
function xOfTime(time: number): number {
  const w = win.value
  return gutterLeft.value + ((time - w.start) / Math.max(1, w.end - w.start)) * plotPx.value
}
function nearestStamp(time: number): number | null {
  const stamps = model.value?.stamps
  if (!stamps?.length)
    return null
  const index = findNearestIndex(stamps.map(s => new Date(s)), time)
  return stamps[index] ?? null
}

const cursorX = computed(() => cursor.value === null ? null : xOfTime(cursor.value))
const cursorVisible = computed(() => cursorX.value !== null && cursorX.value >= gutterLeft.value - 0.5 && cursorX.value <= gutterLeft.value + plotPx.value + 0.5 && !dismissed.value)

const hourLabel = computed(() => hourFormatter(formatLanguage.value, props.zone))
function writeTime(ms: number): string {
  const day = DateTime.fromMillis(ms, { zone: props.zone })
  return `${weekdayShort(day, formatLanguage.value)} ${formatDayMonth(day, formatLanguage.value)} ${hourLabel.value(ms)}`
}

/** What a readout row is called: a value that covers more than an hour says so (`Rain (6 h)`), as it is no hour's own */
function readoutLabel(series: ReadoutSeries, time: number): string {
  const hours = readoutHours(series, time)
  return hours > 1 ? `${series.hover} (${t('meteogram.chart.blockHours', { hours })})` : series.hover
}

const readout = computed(() => {
  const m = model.value
  const time = cursor.value
  if (!m || time === null || !cursorVisible.value)
    return null
  const rows: { id: string, label: string, value: string, colour: string }[] = []
  for (const series of m.readout) {
    const value = readoutValue(series, time)
    if (value === null)
      continue
    rows.push({
      id: series.id,
      label: readoutLabel(series, time),
      value: withUnit(formatNumber(value, locale.value, series.digits), series.unit),
      colour: toneColor(series.tone, theme.value.dark),
    })
  }
  const kind = m.weather.get(time) ?? null
  const symbol = kind ? m.symbols.find(s => s.t === time) : undefined
  return {
    time: writeTime(time),
    weather: kind ? t(`meteogram.chart.weather.${kind}`) : '',
    symbol: symbol ? yrSymbolUrl(yrSymbolFor({ kind: symbol.kind, night: symbol.night, precipitationMm: symbol.precipitationMm, sky: symbol.sky }), theme.value.dark) : null,
    rows,
  }
})

// The readout is as high as its rows need, and the strip that holds the chart clips what is outside it (GH-4761). So it stands at the top of the panels
// where the chart is high enough for it, higher up over the header where it is not (`readoutTop`, from its own height, as the browser laid it out), and
// where even that is not enough (the cloud panel alone at a phone's width, in a language of long labels) the rows scroll in a box of the chart's height,
// with the time, the weather and the close button where they are.
const rowsEl = ref<HTMLElement | null>(null)
const { height: readoutHeight } = useElementSize(readoutEl, { width: 0, height: 0 }, { box: 'border-box' })
const rowsGridEl = ref<HTMLElement | null>(null)
// whether the rows are higher than their box, and whether they are a stop of the keys: they are while they scroll, and while they hold the focus
const rowsOverflow = ref(false)
const rowsScroll = ref(false)
function measureRows() {
  const el = rowsEl.value
  rowsOverflow.value = !!el && el.scrollHeight > el.clientHeight + 1
  // the box that holds the focus stays a stop of the keys (a tabindex taken from under the focus drops it on the page), whatever the hour in it
  rowsScroll.value = rowsOverflow.value || !!el?.contains(document.activeElement)
}
watch([readoutHeight, readout], async () => {
  await nextTick()
  measureRows()
}, { flush: 'post' })
// the focus left the rows: they are measured again, without it (the focus is still on its way while `focusout` is dispatched)
function onRowsFocusOut(event: FocusEvent) {
  if (!rowsEl.value?.contains(event.relatedTarget as Node | null))
    nextTick(measureRows)
}
// the next hour's rows begin at their first, not where the last hour's were scrolled to
watch(cursor, () => {
  if (rowsEl.value)
    rowsEl.value.scrollTop = 0
}, { flush: 'post' })
// a readout at its tallest keeps its height while its rows change (a narrower chart or a font that has loaded wraps a label): the box and the rows are watched
useResizeObserver([rowsEl, rowsGridEl], measureRows)

// docked at an edge of the chart, on the side the crosshair is not on (`readoutPlacement`)
const readoutStyle = computed(() => {
  const placement = readoutPlacement(cursorX.value ?? 0, outerPx.value, readoutSide.value)
  const chartHeight = layout.value?.height ?? 0
  const top = readoutTop(layout.value?.header.height ?? 0, chartHeight, readoutHeight.value)
  return { top: `${top}px`, left: `${placement.left}px`, width: `${placement.width}px`, maxHeight: `${readoutMaxHeight(chartHeight)}px` }
})

/**
 * Puts the crosshair at an hour. A pointer's move to the hour it is at already brings nothing back that Escape took away:
 * a jitter of a pixel is no new hover (1.4.13); a key, a tap or another hour is.
 */
function select(time: number | null, source: 'pointer' | 'keyboard' | 'touch') {
  const same = time === cursor.value && source === cursorSource.value
  cursor.value = time
  cursorSource.value = source
  if (time === null) {
    readoutSide.value = null
    return
  }
  if (!same || source !== 'pointer')
    dismissed.value = false
  // a key puts the readout on the side the crosshair is not on; a pointer keeps the side it found
  readoutSide.value = readoutPlacement(xOfTime(time), outerPx.value, source === 'pointer' ? readoutSide.value : null).side
}
watch(cursor, (time) => {
  if (time === null)
    readoutSide.value = null
})
function dismiss() {
  dismissed.value = true
}
// The readout goes with whatever closes it (Escape, its button, a pointer that leaves the chart): a focus that is in it, in its close button or
// its scrolling rows, would go to the page with it, so the chart keeps it, as it would not have left it
watch(() => readout.value !== null, (open) => {
  if (!open && readoutEl.value?.contains(document.activeElement))
    stageEl.value?.focus({ preventScroll: true })
}, { flush: 'pre' })

function readoutSentence(time: number): string {
  const m = model.value
  if (!m)
    return ''
  const parts: string[] = []
  const kind = m.weather.get(time)
  if (kind)
    parts.push(t(`meteogram.chart.weather.${kind}`))
  for (const series of m.readout) {
    const value = readoutValue(series, time)
    if (value !== null)
      parts.push(`${readoutLabel(series, time)}${t('common.colon')} ${withUnit(formatNumber(value, locale.value, series.digits), series.unit)}`)
  }
  return `${writeTime(time)}${t('common.colon')} ${parts.join('; ')}`
}

// Escape closes the readout wherever the pointer or the focus is, and is left to whatever else it closes (a dialog)
function onDocumentKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape' && readout.value)
    dismiss()
}
watch(() => readout.value !== null, (open) => {
  if (open)
    document.addEventListener('keydown', onDocumentKeydown)
  else
    document.removeEventListener('keydown', onDocumentKeydown)
})

// -- the pointer --------------------------------------------------------------------------------------------------

interface Drag { x0: number, x1: number, active: boolean }
const drag = ref<Drag | null>(null)
let suppressClick = false

function stageX(event: PointerEvent | MouseEvent): number {
  return event.clientX - (stageEl.value?.getBoundingClientRect().left ?? 0)
}
const insidePlot = (x: number) => x >= gutterLeft.value && x <= gutterLeft.value + plotPx.value
const onReadout = (event: Event) => !!readoutEl.value && event.target instanceof Node && readoutEl.value.contains(event.target)

function onPointerDown(event: PointerEvent) {
  // a mouse drags a box to zoom to; a touch scrolls the strip and a pinch is the library's
  if (event.pointerType !== 'mouse' || event.button !== 0 || onReadout(event))
    return
  const x = stageX(event)
  if (!insidePlot(x))
    return
  drag.value = { x0: x, x1: x, active: false }
  ;(event.currentTarget as HTMLElement).setPointerCapture?.(event.pointerId)
}
function onPointerMove(event: PointerEvent) {
  if (event.pointerType === 'touch' || onReadout(event))
    return
  const x = stageX(event)
  if (drag.value) {
    const clamped = Math.min(gutterLeft.value + plotPx.value, Math.max(gutterLeft.value, x))
    drag.value = { ...drag.value, x1: clamped, active: drag.value.active || Math.abs(clamped - drag.value.x0) >= 6 }
    return
  }
  if (!insidePlot(x)) {
    if (cursorSource.value === 'pointer')
      cursor.value = null
    return
  }
  const stamp = nearestStamp(timeAtX(x))
  if (stamp !== null)
    select(stamp, 'pointer')
}
function onPointerUp(event: PointerEvent) {
  const d = drag.value
  drag.value = null
  ;(event.currentTarget as HTMLElement).releasePointerCapture?.(event.pointerId)
  if (!d?.active)
    return
  // a click ends a drag too, and is not a tap to select
  suppressClick = true
  const a = timeAtX(Math.min(d.x0, d.x1))
  const b = timeAtX(Math.max(d.x0, d.x1))
  applyWindow({ start: a, end: b })
}
function onPointerLeave(event: PointerEvent) {
  if (event.pointerType === 'touch' || drag.value)
    return
  // the readout is inside the stage: only leaving the whole of it takes the readout away
  if (cursorSource.value === 'pointer')
    cursor.value = null
}
function onClick(event: MouseEvent) {
  if (suppressClick) {
    suppressClick = false
    return
  }
  if (onReadout(event))
    return
  const x = stageX(event)
  if (!insidePlot(x))
    return
  const stamp = nearestStamp(timeAtX(x))
  if (stamp !== null) {
    // a tap stays until it is closed or tapped away: there is no leaving a touch
    select(stamp, (event as PointerEvent).pointerType === 'touch' ? 'touch' : 'pointer')
  }
}

// -- the keys -----------------------------------------------------------------------------------------------------

function step(stampsToMove: number) {
  const m = model.value
  if (!m || !m.stamps.length)
    return
  const stamps = m.stamps
  let index: number
  if (cursor.value === null) {
    // the first hour in the window
    index = Math.max(0, stamps.findIndex(s => s >= win.value.start))
  }
  else {
    index = Math.min(stamps.length - 1, Math.max(0, stamps.indexOf(cursor.value) + stampsToMove))
  }
  jump(index)
}
function jump(index: number) {
  const m = model.value
  const b = bounds.value
  if (!m || !b)
    return
  const time = m.stamps[Math.min(m.stamps.length - 1, Math.max(0, index))]!
  select(time, 'keyboard')
  // the window follows the crosshair
  applyWindow(revealInstant(win.value, time, b))
  announcement.value = readoutSentence(time)
}
/** The stamps in a number of hours from the crosshair's */
function stampsIn(hoursAway: number): number {
  const m = model.value
  if (!m || cursor.value === null)
    return hoursAway
  const from = m.stamps.indexOf(cursor.value)
  const target = cursor.value + hoursAway * HOUR_MS
  const to = findNearestIndex(m.stamps.map(s => new Date(s)), target)
  return from < 0 ? hoursAway : to - from
}

function onKeydown(event: KeyboardEvent) {
  if (event.altKey || event.ctrlKey || event.metaKey)
    return
  // the keys of the focused rows (a scroll box) are the scroll's: Home, End and the pages scroll it, and an arrow that stepped the hour could
  // take the rows' stop away from under the focus; Shift+Tab back to the close button, where the arrows step the hour again
  if (rowsEl.value?.contains(event.target as Node | null)) {
    // The rows scroll up and down only: a sideways arrow would be the browser's to scroll the strip that holds them with, which takes the crosshair out of
    // the plot, and so would a vertical key where the rows have nothing to scroll (they hold the focus after the hour changed to one that fits), which
    // would scroll the page
    const vertical = ['ArrowUp', 'ArrowDown', 'PageUp', 'PageDown', 'Home', 'End', ' '].includes(event.key)
    if (event.key === 'ArrowLeft' || event.key === 'ArrowRight' || (vertical && !rowsOverflow.value))
      event.preventDefault()
    return
  }
  const m = model.value
  if (!m)
    return
  const sign = (key: string) => key === 'ArrowRight' ? 1 : -1
  switch (event.key) {
    case 'ArrowRight':
    case 'ArrowLeft':
      step(event.shiftKey ? stampsIn(6 * sign(event.key)) : sign(event.key))
      break
    case 'PageUp':
    case 'PageDown':
      step(stampsIn(24 * (event.key === 'PageDown' ? 1 : -1)))
      break
    case 'Home':
      jump(0)
      break
    case 'End':
      jump(m.stamps.length - 1)
      break
    case '+':
    case '=':
      zoomIn()
      break
    case '-':
    case '_':
      zoomOut()
      break
    case '0':
      resetZoom()
      break
    default:
      // anything else, Escape included, is left alone: the document's listener closes the readout, and a dialog still closes
      return
  }
  event.preventDefault()
}
function onBlur(event: FocusEvent) {
  // the focus left the chart: a readout it put there goes with it
  if (cursorSource.value === 'keyboard' && !stageEl.value?.contains(event.relatedTarget as Node | null))
    cursor.value = null
}

// -- drawing ------------------------------------------------------------------------------------------------------

let echarts: ReturnType<typeof import('~/utils/echarts-loader').loadEcharts> | null = null
let chart: ECharts | null = null
let observer: ResizeObserver | null = null

// the newest drawing threw -- the chart's code or its drawing -- and the chart area says so; failures counted, so a Retry
// that fails too is told again
const renderFailed = ref(false)
const renderFailures = ref(0)
// The newest drawing could not import the chart's code: ECharts, or suncalc for the day bands. Where a redeploy has
// replaced its chunk, a Retry asks for the same chunk again and fails every time, and only reloading the page loads the
// new one: the chart area says so, and offers the reload.
const chartCodeNotLoaded = ref(false)
let codeImportFailed = false
// a Retry that works hands its focus on to the chart it drew
useFocusAfterRetry(renderFailed, noticeEl, stageEl)

function importChartCode<T>(load: () => Promise<T>): Promise<T> {
  return load().catch((error) => {
    codeImportFailed = true
    throw error
  })
}
function reloadPage() {
  // forced: the user's click, not a reload loop, which is what Nuxt's guard stops
  reloadNuxtApp({ force: true })
}

let isRendering = false
let renderPending = false
// what the chart on the page was drawn from: a drawing for the same is none (the sun's code arriving changes the model
// the drawing that waited for it has already used)
let drawnFrom: unknown[] | null = null
const drawInputs = () => [model.value, theme.value, outerPx.value, locale.value, now.value]

async function render() {
  if (isRendering) {
    renderPending = true
    return
  }
  if (drawnFrom && chart && drawInputs().every((input, i) => input === drawnFrom![i]))
    return
  isRendering = true
  renderPending = false
  codeImportFailed = false
  try {
    await draw()
    renderFailed.value = false
  }
  catch (error) {
    console.error('The chart could not be drawn', error)
    // a drawing queued meanwhile draws next, and tells its own outcome
    if (!renderPending) {
      renderFailed.value = true
      chartCodeNotLoaded.value = codeImportFailed
      renderFailures.value++
    }
  }
  finally {
    isRendering = false
    if (renderPending)
      void render()
  }
}
// a drawing that failed (the chart's code did not load) is made again when the connection returns, as its Retry would (GH-4866)
useRetryWhenOnline(() => renderFailed.value, () => render())

function fontFamily(): string {
  return getComputedStyle(document.body).fontFamily || 'system-ui, sans-serif'
}

function onDataZoom(event: any) {
  const b = bounds.value
  if (!b)
    return
  const e = event?.batch?.[0] ?? event
  let start: number | undefined = e.startValue
  let end: number | undefined = e.endValue
  if (start === undefined || end === undefined) {
    if (e.start === undefined || e.end === undefined)
      return
    start = b.start + (e.start / 100) * (b.end - b.start)
    end = b.start + (e.end / 100) * (b.end - b.start)
  }
  // the echo of a window this component set itself is no news
  if (Math.abs(start - win.value.start) < 1000 && Math.abs(end - win.value.end) < 1000)
    return
  applyWindow({ start, end })
}

function disposeChart() {
  chart?.dispose()
  chart = null
  drawnFrom = null
}

async function draw() {
  await nextTick()
  if (!chartEl.value || !model.value || !layout.value) {
    disposeChart()
    return
  }
  performance.mark('meteogram:draw-start')
  echarts ??= await importChartCode(async () => (await import('~/utils/echarts-loader')).loadEcharts())
  // the day bands are the sun at the station; without a station there are none to work out
  if (latitude.value !== null && longitude.value !== null && !sun.value)
    sun.value = await importChartCode(() => import('suncalc'))
  // the page may have changed under the awaits
  const el = chartEl.value
  const m = model.value
  const lay = layout.value
  if (!el || !m || !lay) {
    disposeChart()
    return
  }
  if (!chart || chart.getDom() !== el) {
    disposeChart()
    chart = echarts.init(el, null, { renderer: 'svg', width: outerPx.value, height: lay.height })
    chart.on('datazoom', onDataZoom)
  }
  chart.resize({ width: outerPx.value, height: lay.height })
  chart.setOption(meteogramOption({
    model: m,
    frame: { ...frame.value, layout: lay },
    theme: theme.value,
    window: win.value,
    now: now.value,
    fontFamily: fontFamily(),
    locale: locale.value,
    hourLabel: hourLabel.value,
  }), { notMerge: true })
  // the size it is drawn at, as a viewBox: on paper (main.css) the SVG is as wide as the sheet and its content is scaled with it
  el.querySelector('svg')?.setAttribute('viewBox', `0 0 ${outerPx.value} ${lay.height}`)
  drawnFrom = drawInputs()
  el.dataset.chartScheme = theme.value.dark ? 'dark' : 'light'
  el.dataset.drawn = 'true'
  performance.mark('meteogram:drawn')
}

let clock: ReturnType<typeof setInterval> | undefined

watch([model, theme, outerPx, locale, now], () => void render())
// the window moves without drawing the chart again
watch(win, (next) => {
  chart?.dispatchAction({ type: 'dataZoom', dataZoomId: 'zoom', startValue: next.start, endValue: next.end })
})

onMounted(() => {
  measure()
  if (typeof ResizeObserver !== 'undefined' && rootEl.value) {
    observer = new ResizeObserver(() => measure())
    observer.observe(rootEl.value)
  }
  clock = setInterval(() => {
    now.value = Date.now()
  }, 60_000)
  void render()
})
onBeforeUnmount(() => {
  observer?.disconnect()
  cancelAnimationFrame(scrollFrame)
  clearInterval(clock)
  document.removeEventListener('keydown', onDocumentKeydown)
  disposeChart()
})

defineExpose({ resetZoom, zoomIn, zoomOut, shift, win, atStart, atEnd, atMaxZoom, atMinZoom, renderFailed, renderFailures, gutterLeft, plotPx })

const selectionStyle = computed(() => {
  const d = drag.value
  if (!d?.active)
    return null
  return { left: `${Math.min(d.x0, d.x1)}px`, width: `${Math.abs(d.x1 - d.x0)}px`, top: `${layout.value?.header.height ?? 0}px`, height: `${(layout.value?.height ?? 0) - (layout.value?.header.height ?? 0)}px` }
})
</script>

<template>
  <div ref="rootEl" class="meteogram-chart" :class="widget ? undefined : 'app-chart'" :data-widget="widget ? '' : undefined">
    <div
      v-if="renderFailed"
      ref="chartNotice"
      class="flex flex-wrap items-center justify-center gap-3 p-4 text-red-600 dark:text-red-400"
    >
      <!-- mounted anew for each failure, so a Retry that fails too is announced again; the button stays, and keeps its focus -->
      <span :key="renderFailures" role="alert" class="text-center">
        <span class="font-medium">{{ t('dataViewer.chartNotDrawn') }}</span>
        <!-- a sentence apart from the note, which ends with no full stop: the alert's text, as a screen reader reads it,
             otherwise runs the two together -->
        <template v-if="chartCodeNotLoaded">
          <span class="sr-only">{{ '. ' }}</span>
          <span class="block text-sm">{{ t('dataViewer.chartCodeNotLoaded') }}</span>
        </template>
      </span>
      <UButton :label="t('common.retry')" icon="i-ph-arrow-clockwise" size="sm" color="neutral" variant="outline" @click="render()" />
      <UButton v-if="chartCodeNotLoaded" :label="t('common.reloadPage')" icon="i-ph-arrows-clockwise" size="sm" color="neutral" variant="outline" @click="reloadPage()" />
    </div>

    <!-- the strip scrolls and the chart stays where it is: the axes are always in view -->
    <!-- as wide as the chart: the strip is the forecast and the gutters wide, and a scroller wider than that would reach less of it than the window does -->
    <div ref="scrollerEl" class="mg-scroller" data-testid="meteogram-scroller" :style="{ width: `${outerPx}px`, maxWidth: '100%' }" @scroll.passive="onScroll">
      <div class="mg-track" :style="{ width: `${strip.width || outerPx}px`, height: `${layout?.height ?? 0}px` }">
        <!-- a figure, as the app's other charts, and no landmark; one tab stop for the whole chart (Chartability) -->
        <div
          ref="stageEl"
          class="mg-stage"
          role="figure"
          tabindex="0"
          :aria-label="label"
          :aria-describedby="[describedBy, hintId].filter(Boolean).join(' ')"
          aria-keyshortcuts="ArrowLeft ArrowRight Shift+ArrowLeft Shift+ArrowRight PageUp PageDown Home End + - 0 Escape"
          :style="{ width: `${outerPx}px`, height: `${layout?.height ?? 0}px` }"
          @keydown="onKeydown"
          @blur.capture="onBlur"
          @pointerdown="onPointerDown"
          @pointermove="onPointerMove"
          @pointerup="onPointerUp"
          @pointercancel="onPointerUp"
          @pointerleave="onPointerLeave"
          @click="onClick"
          @dblclick="resetZoom"
        >
          <div ref="chartEl" class="mg-canvas" aria-hidden="true" :style="{ width: `${outerPx}px`, height: `${layout?.height ?? 0}px` }" />
          <div
            v-if="cursorVisible && cursorX !== null"
            class="mg-cursor"
            aria-hidden="true"
            :style="{ left: `${cursorX}px`, top: `${layout?.header.height ?? 0}px`, height: `${(layout?.height ?? 0) - (layout?.header.height ?? 0)}px` }"
          />
          <div v-if="selectionStyle" class="mg-selection" aria-hidden="true" :style="selectionStyle" />
          <div
            v-if="readout"
            :id="readoutId"
            ref="readoutEl"
            class="mg-readout"
            :class="{ 'mg-readout-narrow': outerPx < 520 }"
            role="group"
            :aria-label="t('meteogram.chart.readoutFor', { time: readout.time })"
            :style="readoutStyle"
            data-testid="meteogram-readout"
            data-closes-on-escape
          >
            <div class="flex shrink-0 items-start gap-2">
              <img v-if="readout.symbol" :src="readout.symbol" alt="" width="28" height="28" class="size-7 shrink-0">
              <div class="min-w-0 flex-1">
                <div :id="readoutTimeId" class="font-semibold text-highlighted tabular-nums">
                  {{ readout.time }}
                </div>
                <div v-if="readout.weather" class="text-xs text-muted">
                  {{ readout.weather }}
                </div>
              </div>
              <button
                type="button"
                class="mg-close"
                :aria-label="t('meteogram.chart.readoutClose')"
                :title="t('meteogram.chart.readoutClose')"
                @click.stop="dismiss"
              >
                <UIcon name="i-ph-x" class="size-3.5" aria-hidden="true" />
              </button>
            </div>
            <!-- the label's track may be as narrow as the box makes it (`minmax(0, 1fr)`: a `1fr` track keeps the width of its longest word, which
                 pushed `Wahrscheinlichkeit` out of a phone's readout, GH-4757), and a word that is still too long is hyphenated in the page's
                 language where the browser can, and broken where it cannot; the value keeps its column -->
            <!-- the rows scroll where the chart is too short for them (GH-4761), and a scroll box is a stop of the keys, which says what it holds -->
            <!-- on a box of its own, named by the time line, so that the list keeps its terms and values (a role on the `dl` would take them away) -->
            <div
              ref="rowsEl"
              class="mg-rows mt-1.5"
              :class="{ 'mg-rows-scroll': rowsOverflow }"
              :tabindex="rowsScroll ? 0 : undefined"
              :role="rowsScroll ? 'group' : undefined"
              :aria-labelledby="rowsScroll ? readoutTimeId : undefined"
              @focusout="onRowsFocusOut"
            >
              <dl ref="rowsGridEl" class="m-0 grid grid-cols-[minmax(0,1fr)_auto] gap-x-2 gap-y-0.5">
                <template v-for="row in readout.rows" :key="row.id">
                  <dt class="flex items-center gap-1.5 text-toned">
                    <span class="mg-dot size-2 shrink-0 rounded-full" aria-hidden="true" :style="{ background: row.colour }" /><span class="min-w-0 hyphens-auto wrap-anywhere">{{ row.label }}</span>
                  </dt>
                  <dd class="m-0 whitespace-nowrap text-end font-medium text-highlighted tabular-nums">
                    {{ row.value }}
                  </dd>
                </template>
              </dl>
            </div>
          </div>
        </div>
      </div>
    </div>
    <!-- the credits and the legend, side by side where the width allows: the symbols', the snow forecast's and the thunderstorm band's -->
    <div v-if="model?.symbols.length || snowShown || thunderLegend" class="flex flex-wrap gap-x-4 gap-y-0.5 px-2 pb-1.5 pt-1 text-xs text-muted">
      <!-- the symbols are the work of Yr, under CC BY 4.0, which asks for this credit where they are shown -->
      <WeatherSymbolsCredit v-if="model?.symbols.length" data-testid="meteogram-credit" />
      <!-- the snow forecast is DWD's MOSMIX-SNOW, a product of its own that only some stations have: named where it is drawn -->
      <p v-if="snowShown" data-testid="meteogram-snow-credit">
        {{ t('meteogram.chart.snowCredit') }}
      </p>
      <!-- the thunderstorm band: its source, and what its bars' height and shade say (colour is not the only cue, and the values are in the readout and the table) -->
      <p v-if="thunderLegend" data-testid="meteogram-thunder-legend">
        {{ thunderLegend }}
      </p>
    </div>
    <p :id="hintId" class="sr-only">
      {{ t('meteogram.chart.keysHint') }}
    </p>
    <!-- said when a key steps the crosshair, and not for a pointer's hover -->
    <p class="sr-only" role="status" aria-live="polite" aria-atomic="true" data-testid="meteogram-announce">
      {{ announcement }}
    </p>
  </div>
</template>

<style scoped>
.meteogram-chart {
  position: relative;
}
.mg-scroller {
  overflow-x: auto;
  overflow-y: hidden;
  /* the scroll bar is the browser's, and lies under the chart */
  overscroll-behavior-x: contain;
}
.mg-track {
  position: relative;
}
.mg-stage {
  position: sticky;
  left: 0;
  /* the browser scrolls the strip and the page; the pinch is the chart's, not the page's zoom */
  touch-action: pan-x pan-y;
  user-select: none;
  -webkit-user-select: none;
  cursor: crosshair;
}
.mg-stage:focus-visible {
  outline: 2px solid var(--app-focus-ring);
  outline-offset: -2px;
}
.mg-canvas {
  position: absolute;
  inset: 0 auto auto 0;
}
.mg-cursor {
  position: absolute;
  width: 0;
  border-left: 1px solid var(--ui-text-muted);
  pointer-events: none;
}
.mg-selection {
  position: absolute;
  background: color-mix(in srgb, var(--app-focus-ring) 14%, transparent);
  border: 1px solid var(--app-focus-ring);
  pointer-events: none;
}
.mg-readout {
  position: absolute;
  z-index: 10;
  box-sizing: border-box;
  padding: 0.5rem 0.625rem;
  border-radius: 0.5rem;
  border: 1px solid var(--ui-border-accented);
  background: var(--ui-bg-elevated);
  color: var(--ui-text);
  font-size: 0.8125rem;
  line-height: 1.25rem;
  box-shadow: 0 4px 14px rgb(0 0 0 / 0.18);
  cursor: default;
  user-select: text;
  -webkit-user-select: text;
  /* as high as its rows need, and no higher than the chart (`max-height` is set from it): the rows scroll, the time and the close button do not */
  display: flex;
  flex-direction: column;
}
.mg-rows {
  min-height: 0;
  overflow-y: auto;
  /* the rows scroll up and down only: a value that is wider than a narrow box is cut, and no sideways scroll (which no sideways key could be left to) is made for it */
  overflow-x: hidden;
}
/* the end of rows that scroll is not the page's scroll (rows that do not scroll leave the wheel to the page) */
.mg-rows-scroll {
  overscroll-behavior-y: contain;
}
.mg-rows:focus-visible {
  outline: 2px solid var(--app-focus-ring);
  outline-offset: 1px;
}
.mg-readout-narrow {
  padding: 0.375rem 0.5rem;
  font-size: 0.75rem;
  line-height: 1rem;
}
/* at a phone's width the readout has half the chart: the colour dots, which the words name as well, leave their room to the words */
.mg-readout-narrow .mg-dot {
  display: none;
}
.mg-close {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 1.5rem;
  height: 1.5rem;
  flex-shrink: 0;
  border-radius: 9999px;
  color: var(--ui-text-muted);
  cursor: pointer;
}
.mg-close:hover {
  color: var(--ui-text-highlighted);
  background: var(--ui-bg-accented);
}
.mg-close:focus-visible {
  outline: 2px solid var(--app-focus-ring);
}
</style>
