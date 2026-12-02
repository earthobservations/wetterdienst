import { mountSuspended } from '@nuxt/test-utils/runtime'
import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import Meteogram from '~/components/Meteogram.vue'
import { buildSeries } from '~/utils/meteogram-series'
import { SYMBOL_PLACEHOLDER, tidyChart } from '~/utils/meteogram-svg'
import { drawForecastChart, METEOGRAM_PANELS } from '../../../server/utils/meteogramSvg'
import { FORECAST_UNITS, forecastValues } from '../../helpers/meteogram-forecast'

// The forecast image of the server (`/meteogram.svg`, GH-4583) is held to the chart of the page: the same forecast, the same language, scheme, hours and width, drawn once by
// the page's component (ECharts to an SVG string, as the other tests of it do, `tests/helpers/ssr-echarts.ts`) and once by the server's `drawForecastChart`. What the two draw is
// the same SVG, so the same series, colours, axes, hours, symbols and texts: the image has no copy of the page's numbers, and a change to the chart is a change to both.
const echarts = vi.hoisted(() => ({ ssr: null as any }))
vi.mock('~/utils/echarts-loader', async () => {
  const { createSsrEcharts } = await import('../../helpers/ssr-echarts')
  echarts.ssr = createSsrEcharts()
  return { loadEcharts: () => echarts.ssr }
})
const ssr = () => echarts.ssr as ReturnType<typeof import('../../helpers/ssr-echarts').createSsrEcharts>

// the page's colours are the stylesheet's, which the test's document has none of: the theme of the scheme as the server has it written down (`STATIC_CHART_THEMES`)
const scheme = vi.hoisted(() => ({ current: 'light' as 'light' | 'dark' }))
vi.mock('~/utils/chart-theme', async (importOriginal) => {
  const original = await importOriginal<typeof import('~/utils/chart-theme')>()
  return { ...original, readDocumentChartTheme: vi.fn(() => original.STATIC_CHART_THEMES[scheme.current]) }
})

// the server's catalogues are JSON that the i18n module of the test's Vite turns into messages for the page's own i18n, which a file of the server cannot import there: the words are read
// from the files as they are, through the same lookup (`translatorOf`) the server makes its own of the branch with
vi.mock('../../../server/utils/meteogramMessages', async () => {
  const { readFileSync } = await import('node:fs')
  const { join } = await import('node:path')
  const { translatorOf } = await import('~/utils/message-lookup')
  const branch = (code: string) => JSON.parse(readFileSync(join(__dirname, '..', '..', '..', 'i18n', 'locales', `${code}.json`), 'utf8')).meteogram
  return { messageLanguage: (value: string) => value, translatorFor: (language: string) => translatorOf('meteogram', branch(language), branch('en')) }
})

const STATION = { latitude: 53.63, longitude: 10.0 }
// 10 days of the fixture MOSMIX run, with rain and wind in it and a thunderstorm, from 2026-10-01: past, so that the page's line of the moment is not in it
const ROWS = [...forecastValues({ hours: 240, thunder: hour => hour >= 44 && hour < 48 ? 40 : 1 }), ...Array.from({ length: 241 }, (_, hour) => ({
  station_id: '10384',
  resolution: 'hourly',
  dataset: 'large',
  parameter: 'weather_significant',
  timestamp: new Date(Date.parse('2026-10-01T00:00:00Z') + hour * 3_600_000).toISOString().replace('Z', '+00:00'),
  value: hour >= 40 && hour < 50 ? 61 : hour >= 44 && hour < 48 ? 95 : 3,
  quality_flags: null,
}))]

/** What a drawing is: ECharts' document with the numbers of its ids and the address of a symbol (a file of the page, a placeholder) made alike */
function normalised(svg: string): string {
  return tidyChart(svg)
    .replace(/href="\/yr-symbols\/(?:light|dark)mode\/([\w-]+)\.svg"/g, `href="${SYMBOL_PLACEHOLDER}$1"`)
}

describe('the forecast image is the page\'s chart', { timeout: 30_000 }, () => {
  let wrapper: Awaited<ReturnType<typeof mountSuspended>> | undefined
  afterEach(async () => {
    wrapper?.unmount()
    wrapper = undefined
    document.body.innerHTML = ''
    document.documentElement.classList.remove('dark')
    document.body.style.fontFamily = ''
    await useNuxtApp().$i18n.setLocale('en')
  })

  async function pageSvg(name: 'light' | 'dark', language: 'en' | 'de' = 'en') {
    // the language of the page: its day names, hours, dates and decimal separators are those of the language (`formatLanguage` and `locale`)
    await useNuxtApp().$i18n.setLocale(language)
    scheme.current = name
    // the page draws in the face of its body, which is the image's here, so that the two are of one font
    document.body.style.fontFamily = IMAGE_FONT_FAMILY
    // the page reads its theme again where the class of <html> changes
    document.documentElement.classList.toggle('dark', name === 'dark')
    await flushPromises()
    echarts.ssr?.clear()
    // the page's horizon of 48 hours, which is the image's default: the page opens on as many hours as its plot holds and scrolls to the rest, the image shows all that it is asked for, and the two are the
    // same where the hours fit (48 hours fill 800 px; `meteogram-chart.test.ts` holds the image to showing every hour of a longer one)
    wrapper = await mountSuspended(Meteogram, { props: { values: [], stationName: 'HAMBURG-FU.', stationCoords: STATION, units: FORECAST_UNITS }, attachTo: document.body })
    await wrapper.setProps({ values: ROWS })
    ;(wrapper.vm as any).horizonHours = 48
    await vi.waitFor(() => expect(ssr().calls.setOption).toHaveBeenCalled(), { timeout: 5000 })
    // the chart is drawn again for the horizon, and it is the drawing of the 48 hours that is wanted
    await vi.waitFor(() => expect(ssr().option().dataZoom[0].endValue).toBeLessThanOrEqual(Date.parse('2026-10-01T00:00:00Z') + 48 * 3_600_000), { timeout: 5000 })
    await flushPromises()
    // the last drawing is the chart as the scheme and the data give it
    return ssr().svg()
  }

  it.each([['light', 'en'], ['dark', 'en'], ['light', 'de'], ['dark', 'de']] as const)('draws the same SVG in the %s scheme in %s: the series, their colours, the axes, the hours, the symbols and the words', async (name, language) => {
    const page = await pageSvg(name, language)
    const { loadEcharts } = await vi.importActual<typeof import('~/utils/echarts-loader')>('~/utils/echarts-loader')
    const drawn = await drawForecastChart(
      { station: { id: '10384', name: 'HAMBURG-FU.', ...STATION }, series: buildSeries(ROWS as never), units: FORECAST_UNITS, attribution: '', license: null, run: null, expiresAt: 0 },
      { station: '10384', theme: name, width: 800, hours: 48, language, panels: METEOGRAM_PANELS },
      loadEcharts,
    )

    expect(page.length).toBeGreaterThan(20_000)
    expect(normalised(drawn.chart)).toBe(normalised(page))
    // and it is the chart's own: its panels, symbols and colours of the scheme are in it
    expect(drawn.chart).toContain('wetterdienst-symbol:')
    expect(drawn.drawing.model.panels).toEqual(expect.arrayContaining(['wind', 'precip', 'thunder', 'cloud', 'temp', 'pressure']))
    expect(drawn.chart).toContain(name === 'dark' ? 'rgb(220,227,238)' : 'rgb(30,43,66)')
    // the language is the page's: German days and dates and its decimal separator are in the drawing, English ones are not
    expect(drawn.chart).toContain(language === 'de' ? '>Do 01.10.<' : '>Thu 01/10<')
  })

  it('draws a different SVG where the hours, the panels or the width are not the page\'s: the comparison is not blind', async () => {
    const page = await pageSvg('light')
    const { loadEcharts } = await vi.importActual<typeof import('~/utils/echarts-loader')>('~/utils/echarts-loader')
    const language = useNuxtApp().$i18n.locale.value as 'en'
    const forecast = { station: { id: '10384', name: 'HAMBURG-FU.', ...STATION }, series: buildSeries(ROWS as never), units: FORECAST_UNITS, attribution: '', license: null, run: null, expiresAt: 0 }
    const request = { station: '10384', theme: 'light', width: 800, hours: 48, language, panels: METEOGRAM_PANELS } as const

    for (const other of [{ ...request, hours: 72 }, { ...request, panels: ['temp'] as const }, { ...request, width: 640 }, { ...request, theme: 'dark' as const }]) {
      const drawn = await drawForecastChart(forecast, other, loadEcharts)
      expect(normalised(drawn.chart)).not.toBe(normalised(page))
    }
  })
})

describe('the words of the server\'s image are the page\'s', { timeout: 30_000 }, () => {
  // every `{name}` the chart's messages have
  const NAMED = { name: 'Hamburg', unit: '°C', amount: '10 cm', hours: '6', from: 'FROM', to: 'TO', min: '-3.5', max: '7.2', time: 'TIME', threshold: '10 %', low: '10 %', mid: '30 %', high: '60 %', yr: 'Yr', licence: 'CC BY 4.0', zone: 'Europe/Berlin' }
  const keys = (node: unknown, prefix: string): string[] => typeof node === 'string' ? [prefix] : Object.entries(node as object).flatMap(([key, value]) => keys(value, `${prefix}.${key}`))

  it.each(['en', 'de', 'fr'] as const)('answers every message of the chart in %s as vue-i18n does, with its places filled', async (language) => {
    const { translatorFor } = await import('../../../server/utils/meteogramMessages')
    const { $i18n } = useNuxtApp()
    await $i18n.setLocale(language)
    try {
      const { readFileSync } = await import('node:fs')
      const { join } = await import('node:path')
      const all = keys(JSON.parse(readFileSync(join(__dirname, '..', '..', '..', 'i18n', 'locales', 'en.json'), 'utf8')).meteogram, 'meteogram')
      expect(all.length).toBeGreaterThan(100)
      const t = translatorFor(language)
      for (const key of all)
        expect(t(key, NAMED), `${language} ${key}`).toBe($i18n.t(key, NAMED))
    }
    finally {
      await $i18n.setLocale('en')
    }
  })
})
