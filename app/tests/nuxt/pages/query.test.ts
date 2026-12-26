import type { ProviderNetworkCoverageResponse, Station, Value } from '#shared/types/api'
import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { flushPromises } from '@vue/test-utils'
import { getQuery, setHeader, setResponseStatus } from 'h3'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { clearNuxtData, useNuxtApp } from '#imports'
import { CATALOG_REQUESTS_AT_ONCE, forgetQueryCaches, useQueryCatalog } from '~/composables/useQueryCatalog'
import QueryPage from '~/pages/query.vue'
import { QueryEngine } from '~/utils/query-engine'
import { CATALOGUE_TIMEOUT_MS } from '~/utils/within-deadline'
import { coverageAnswer, glossaryAnswer } from '../fixtures/coverage'
import { providersAnswer } from '../fixtures/providers'

// The Query page (GH-4554), with its DuckDB answered by DuckDB-wasm's Node build (the engine of the browser, in its Node build)
// and the REST API answered by endpoints that record what was asked: that the page asks for what its plan says and for nothing
// more, that a query it refuses asks for no values, and what it shows of the result.

// the chart is drawn by ECharts as SVG, which the test's document cannot lay out: a recorder takes what it is asked to draw
const echarts = vi.hoisted(() => ({
  option: null as Record<string, any> | null,
  draws: 0,
  disposed: 0,
}))
/** How often the page asked the editor for its suggestions again (GH-4722) */
const editorCalls = vi.hoisted(() => ({ suggestAgain: 0 }))
vi.mock('~/utils/echarts-loader', () => ({
  loadEcharts: () => ({
    init: (element: HTMLElement) => ({
      getDom: () => element,
      resize: () => {},
      setOption: (option: Record<string, any>) => {
        echarts.option = option
        echarts.draws++
      },
      dispose: () => {
        echarts.disposed++
      },
    }),
  }),
}))
vi.mock('~/utils/query-engine', async (importOriginal) => {
  const original = await importOriginal<typeof import('~/utils/query-engine')>()
  const { nodeBackend } = await import('../../helpers/query-node-backend')
  return { ...original, browserBackend: nodeBackend }
})
// the editor is CodeMirror, which lays out text with a layout engine the test's document has none of: a text field with the same contract
vi.mock('~/components/QueryEditor.vue', async () => {
  const { defineComponent, h } = await import('vue')
  return {
    __esModule: true,
    default: defineComponent({
      props: { modelValue: String, label: String },
      emits: ['update:modelValue', 'run', 'plan', 'need'],
      setup(props, { emit, expose }) {
        expose({ focus: () => {}, insert: (text: string) => emit('update:modelValue', `${props.modelValue}${text}`), suggestAgain: () => void editorCalls.suggestAgain++ })
        return () => h('textarea', { 'data-testid': 'query-editor-stand-in', 'aria-label': props.label, 'value': props.modelValue, 'onInput': (event: Event) => emit('update:modelValue', (event.target as HTMLTextAreaElement).value), 'onKeydown': (event: KeyboardEvent) => event.key === 'Enter' && event.ctrlKey && emit('run') })
      },
    }),
  }
})

const STATIONS: Station[] = [
  { station_id: '01975', name: 'Hamburg-Fuhlsbüttel', region: 'Hamburg', latitude: 53.63, longitude: 9.99, elevation: 11, start_timestamp: '1891-01-01T00:00:00+00:00', end_timestamp: null },
  { station_id: '03987', name: 'Potsdam', region: 'Brandenburg', latitude: 52.38, longitude: 13.06, elevation: 81, start_timestamp: '1893-01-01T00:00:00+00:00', end_timestamp: null },
  { station_id: '05792', name: 'Zugspitze', region: 'Bayern', latitude: 47.42, longitude: 10.98, elevation: 2964, start_timestamp: '1900-01-01T00:00:00+00:00', end_timestamp: null },
]

const COVERAGE: ProviderNetworkCoverageResponse = {
  daily: {
    description: null,
    datasets: {
      climate_summary: {
        description: 'Daily station observations.',
        parameters: [
          { name: 'temperature_air_mean_2m', name_original: 'tmk', unit_type: 'temperature', unit: 'degree_celsius', description: 'Daily mean of temperature at 2 m height.' },
          { name: 'precipitation_amount', name_original: 'rsk', unit_type: 'precipitation', unit: 'millimeter', description: 'Daily precipitation height.' },
        ],
      },
    },
  },
}

const asked: { path: string, query: Record<string, string> }[] = []
let valuesStatus = 200
/** What the list of providers is answered with: held until a gate is opened, or refused with this status (GH-4721) */
let providersGate: Promise<void> | null = null
let providersStatus = 200
/** The station list is held until this is opened */
let stationsGate: Promise<void> | null = null
/** The coverage is held until this is opened (GH-5050) */
let coverageGate: Promise<void> | null = null
/** What the coverage and the station list are refused with (GH-4964): 200 for an answer */
let coverageStatus = 200
let stationsStatus = 200
/** The problem the backend answers a refusal with: a 503 of a busy backend, which asks for 30 s and is therefore not asked again */
function refuse(event: Parameters<typeof setResponseStatus>[0], status: number) {
  setResponseStatus(event, status)
  setHeader(event, 'retry-after', 30)
  return { type: 'urn:wetterdienst:problem:unavailable', title: 'Service Unavailable', status, detail: 'The server is busy, try again in 30 seconds.' }
}
function valuesAnswer(query: Record<string, string>) {
  const stations = query.stations!.split(',')
  const values: Value[] = stations.flatMap((station_id, index) => [1, 2, 3].map(day => ({
    station_id,
    resolution: 'daily',
    dataset: 'climate_summary',
    parameter: 'temperature_air_mean_2m',
    timestamp: `2020-01-0${day}T00:00:00.000000+00:00`,
    value: (index + 1) * 10 + day,
    quality_flags: null,
  })))
  return {
    metadata: {
      provider: { name_local: 'Deutscher Wetterdienst', license: { spdx_id: 'CC-BY-4.0', name: 'Creative Commons Attribution 4.0 International', url: 'https://creativecommons.org/licenses/by/4.0/' }, attribution: 'Source: Deutscher Wetterdienst' },
      warnings: [
        { code: 'x', message: 'one `station` has a gap' },
        { code: 'station-without-rows', message: 'No rows of `stations`', stations: ['01975'] },
      ],
    },
    values,
  }
}
for (const path of ['coverage', 'glossary', 'stations', 'values', 'version', 'providers']) {
  registerEndpoint(`/api/${path}`, async (event) => {
    const query = getQuery(event) as Record<string, string>
    asked.push({ path, query })
    if (path === 'providers') {
      await providersGate
      if (providersStatus !== 200) {
        setResponseStatus(event, providersStatus)
        return { type: 'urn:wetterdienst:problem:upstream', title: 'Bad Gateway', status: providersStatus, detail: 'The backend is not reachable.' }
      }
      // AEMET needs a key that this server does not have
      const answer = providersAnswer()
      for (const network of answer.providers.find(provider => provider.provider === 'aemet')?.networks ?? [])
        network.configured = false
      return answer
    }
    if (path === 'coverage') {
      await coverageGate
      return coverageStatus === 200 ? coverageAnswer(COVERAGE) : refuse(event, coverageStatus)
    }
    if (path === 'glossary')
      return glossaryAnswer([{ name: 'temperature_air_mean_2m', unit_type: 'temperature', unit: 'degree_celsius', unit_symbol: '°C', description: 'Mean air temperature at 2 m height.', aggregation: 'mean' }])
    if (path === 'stations') {
      await stationsGate
      return stationsStatus === 200 ? { stations: STATIONS } : refuse(event, stationsStatus)
    }
    if (path === 'version')
      return { version: 'test', limits: { max_rows: 500_000, max_stations: 100, max_stream_rows: 10_000_000 } }
    if (valuesStatus !== 200) {
      setResponseStatus(event, valuesStatus)
      return { type: 'urn:wetterdienst:problem:limit-exceeded', title: 'Bad Request', status: valuesStatus, detail: 'The request would return about 900000 rows; at most 500000.', limit: 'rows', maximum: 500000, requested: 900000 }
    }
    return valuesAnswer(query)
  })
}

const WIDE = 'wetterdienst.dwd.observation.daily.climate_summary'
const STATIONS_TABLE = 'wetterdienst.dwd.observation.stations'
const MEAN = `SELECT s.name, round(avg(w.temperature_air_mean_2m), 1) AS mean
FROM ${WIDE} w
JOIN ${STATIONS_TABLE} s USING (station_id)
WHERE s.name IN ('Hamburg-Fuhlsbüttel', 'Potsdam')
  AND w.timestamp BETWEEN '2020-01-01' AND '2020-01-31'
GROUP BY ALL ORDER BY s.name`
const SERIES = `SELECT w.timestamp, w.station_id, w.temperature_air_mean_2m
FROM ${WIDE} w
WHERE w.station_id IN ('01975', '03987') AND w.timestamp BETWEEN '2020-01-01' AND '2020-01-31'
ORDER BY 2, 1`

/** A gate: a promise that is held until the test lets it go */
function gate() {
  let open!: () => void
  const promise = new Promise<void>((resolve) => {
    open = resolve
  })
  return { promise, open }
}

const mounted: Array<{ unmount: () => void }> = []
async function mountQuery(waitForProviders = true) {
  const wrapper = await mountSuspended(QueryPage, { route: '/query', attachTo: document.body })
  mounted.push(wrapper)
  if (!waitForProviders)
    return wrapper
  // a query is read against the networks of `GET /api/providers`: a run waits for them (GH-4721), but the views of a result are opened
  // by a click that a run which has not finished would meet too early (GH-4715). The list of the tables has them when they are in
  await vi.waitFor(() => expect(wrapper.find('[data-testid="query-tree"]').text()).toContain('dwd'), { timeout: 20_000 })
  return wrapper
}
type Wrapper = Awaited<ReturnType<typeof mountQuery>>
const byId = (wrapper: Wrapper, id: string) => wrapper.find(`[data-testid="${id}"]`)

async function write(wrapper: Wrapper, sql: string) {
  await byId(wrapper, 'query-editor-stand-in').setValue(sql)
}
async function run(wrapper: Wrapper, sql: string, button = 'query-run') {
  await write(wrapper, sql)
  await byId(wrapper, button).trigger('click')
  await vi.waitFor(() => expect(byId(wrapper, 'query-phase').exists()).toBe(false), { timeout: 20_000 })
  await flushPromises()
}
/** Opens a view of the result, once the result has its button: a click on one that is not there is no click, and the page says why in its failure (GH-4715) */
async function openView(wrapper: Wrapper, name: 'table' | 'chart' | 'columns') {
  await vi.waitFor(() => expect(byId(wrapper, `query-view-${name}`).exists(), byId(wrapper, 'query-failure').exists() ? byId(wrapper, 'query-failure').text() : 'the run has no result').toBe(true), { timeout: 20_000 })
  await byId(wrapper, `query-view-${name}`).trigger('click')
}
const valuesAsked = () => asked.filter(entry => entry.path === 'values').map(entry => entry.query)

afterEach(() => {
  mounted.splice(0).forEach(wrapper => wrapper.unmount())
  asked.length = 0
  valuesStatus = 200
  providersGate = null
  providersStatus = 200
  stationsGate = null
  coverageGate = null
  vi.useRealTimers()
  coverageStatus = 200
  stationsStatus = 200
  editorCalls.suggestAgain = 0
  forgetQueryCaches()
  clearNuxtData()
})

describe('the query page', () => {
  it('is a page of its own and asks for nothing until a query is run', async () => {
    const wrapper = await mountQuery()
    expect(wrapper.find('h1').text()).toBe('Query')
    expect(byId(wrapper, 'query-plan-empty').exists()).toBe(true)
    expect(byId(wrapper, 'tool-placeholder').exists()).toBe(true)
    expect(asked.filter(entry => entry.path !== 'providers' && entry.path !== 'version')).toEqual([])
  })

  it('lists the providers with the networks that have tables, and puts a table into the query on its button', async () => {
    const wrapper = await mountQuery()
    const tree = byId(wrapper, 'query-tree')
    await vi.waitFor(() => expect(tree.text()).toContain('dwd'))
    // dwd has the observation and the radar, which is no timeseries network and has no table: one network of tables
    const provider = tree.findAll('button').find(button => button.text().startsWith('dwd'))!
    expect(provider.text()).toMatch(/^dwd\s*1$/)
    await provider.trigger('click')
    expect(tree.text()).toContain('observation')
    expect(tree.text()).not.toContain('radar')
    // a network's tables are read when it is opened, and a table's button puts its name into the query
    await tree.findAll('button').find(button => button.text().startsWith('observation'))!.trigger('click')
    await vi.waitFor(() => expect(tree.text()).toContain('daily.climate_summary'))
    expect(asked.filter(entry => entry.path === 'coverage')).toHaveLength(1)
    await write(wrapper, 'SELECT * FROM ')
    await tree.findAll('button').find(button => button.text() === 'daily.climate_summary')!.trigger('click')
    expect((byId(wrapper, 'query-editor-stand-in').element as HTMLTextAreaElement).value).toBe(`SELECT * FROM ${WIDE}`)
    // the long table of the dataset has a button of its own, and a parameter goes in as the name of its column
    await write(wrapper, 'SELECT ')
    await tree.findAll('button').find(button => button.text() === '.long')!.trigger('click')
    expect((byId(wrapper, 'query-editor-stand-in').element as HTMLTextAreaElement).value).toBe(`SELECT ${WIDE}.long`)
    await tree.find('button[aria-label^="Show the parameters of daily/climate_summary"]').trigger('click')
    await write(wrapper, 'SELECT ')
    await tree.findAll('button').find(button => button.text().startsWith('precipitation_amount'))!.trigger('click')
    expect((byId(wrapper, 'query-editor-stand-in').element as HTMLTextAreaElement).value).toBe('SELECT precipitation_amount')
  })

  it('runs the query: the plan names the one request, the values come, the query runs on them, the credit is shown', async () => {
    const wrapper = await mountQuery()
    await run(wrapper, MEAN)
    expect(byId(wrapper, 'query-failure').exists()).toBe(false)
    expect(valuesAsked()).toEqual([{
      provider: 'dwd',
      network: 'observation',
      parameters: 'daily/climate_summary/temperature_air_mean_2m',
      stations: '01975,03987',
      timestamp: '2020-01-01/2020-01-31',
      shape: 'long',
      humanize: 'true',
      convert_units: 'true',
    }])
    const plan = byId(wrapper, 'query-plan')
    expect(plan.text()).toContain('/api/values?provider=dwd&network=observation&parameters=daily/climate_summary/temperature_air_mean_2m&stations=01975,03987')
    expect(plan.text()).toContain('Stations: 2, parameters: 1')
    expect(plan.text()).toContain(WIDE)
    expect(byId(wrapper, 'query-request-parameters').text()).toBe('Parameters asked for: temperature_air_mean_2m')
    expect(plan.text()).toContain('Values: up to about 62')
    // one parameter: the rows of the table are the values
    expect(byId(wrapper, 'query-request-table-rows').exists()).toBe(false)
    expect(plan.text()).toContain('s.name IN (\'Hamburg-Fuhlsbüttel\', \'Potsdam\')')
    expect(plan.text()).toContain('w.timestamp 2020-01-01 … 2020-01-31')
    expect(byId(wrapper, 'query-count').text()).toBe('Rows: 2')
    const rows = byId(wrapper, 'query-result').findAll('tbody tr').map(row => row.findAll('td').map(cell => cell.text()))
    expect(rows).toEqual([['Hamburg-Fuhlsbüttel', '12'], ['Potsdam', '22']])
    expect(byId(wrapper, 'query-credit').text()).toContain('Source: Deutscher Wetterdienst')
    expect(byId(wrapper, 'query-credit').text()).toContain('Creative Commons Attribution 4.0 International')
    const warnings = byId(wrapper, 'query-answer-warnings')
    expect(warnings.text()).toContain('The server said: one station has a gap')
    expect(warnings.find('span[lang="en"]').text()).toBe('one station has a gap')
    // a code the app knows is worded, with the station's name from the list, and no control of the Explorer
    expect(warnings.text()).toContain('Some chosen stations have no data in this result')
    expect(warnings.text()).toContain('Hamburg-Fuhlsbüttel (01975)')
    expect(warnings.text()).not.toContain('Date Range')
  })

  it('reads the stations list once for the visit, and the coverage of a network once', async () => {
    const wrapper = await mountQuery()
    await run(wrapper, MEAN)
    await run(wrapper, MEAN)
    expect(asked.filter(entry => entry.path === 'stations')).toHaveLength(1)
    expect(asked.filter(entry => entry.path === 'coverage')).toHaveLength(1)
    expect(valuesAsked()).toHaveLength(2)
  })

  it('shows the plan and asks for no values on Plan', async () => {
    const wrapper = await mountQuery()
    await run(wrapper, MEAN, 'query-plan-only')
    expect(byId(wrapper, 'query-request-url').exists()).toBe(true)
    expect(valuesAsked()).toEqual([])
    expect(byId(wrapper, 'query-result').exists()).toBe(false)
  })

  it('answers a stations-only query from the list, with no values asked for', async () => {
    const wrapper = await mountQuery()
    await run(wrapper, `SELECT name FROM ${STATIONS_TABLE} WHERE region = 'Bayern'`)
    expect(valuesAsked()).toEqual([])
    expect(byId(wrapper, 'query-count').text()).toBe('Rows: 1')
    expect(byId(wrapper, 'query-plan-values').text()).toContain('No values are asked for')
    expect(byId(wrapper, 'query-plan-here').text()).toContain('stations.region')
  })

  it.each([
    ['no window', `SELECT * FROM ${WIDE} WHERE station_id = '01975'`, 'has no time window'],
    ['no station', `SELECT * FROM ${WIDE} WHERE timestamp BETWEEN '2020-01-01' AND '2020-01-31'`, 'has no condition that names stations'],
    ['a station that does not exist', `SELECT * FROM ${WIDE} v JOIN ${STATIONS_TABLE} s USING (station_id) WHERE s.name = 'Atlantis' AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-31'`, 'No station matches'],
    ['an OR across tables', `SELECT * FROM ${WIDE} v JOIN ${STATIONS_TABLE} s USING (station_id) WHERE (s.name = 'Potsdam' OR v.temperature_air_mean_2m > 5) AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-31'`, 'has no condition that names stations'],
    ['an unknown provider', `SELECT * FROM wetterdienst.dwdd.observation.stations`, 'is not a provider'],
    ['an unknown network', `SELECT * FROM wetterdienst.dwd.observations.stations`, 'has no network observations'],
    ['an unknown dataset, with the names that are close', `SELECT * FROM wetterdienst.dwd.observation.daily.climate_sumary WHERE station_id = '01975'`, `Did you mean ${WIDE}?`],
    ['a name that stops short', `SELECT * FROM wetterdienst.dwd.observation.daily`, 'is not a table of the providers'],
    ['a table with no provider', `SELECT * FROM stations`, 'is not a table of the providers'],
    ['the name tables had before', `SELECT * FROM dwd.observation."daily/climate_summary" WHERE station_id = '01975'`, 'Did you mean wetterdienst.dwd.observation.daily.climate_summary?'],
    ['wetterdienst as a CTE', `WITH wetterdienst AS (SELECT 1 AS a) SELECT * FROM wetterdienst`, 'is the first word of the names of the tables'],
    ['wetterdienst as an alias', `SELECT * FROM ${STATIONS_TABLE} AS "Wetterdienst"`, 'is the first word of the names of the tables'],
    ['a table in a TABLE statement', `SELECT count(*) FROM (TABLE ${STATIONS_TABLE}) s`, `TABLE ${STATIONS_TABLE} is not read by this page`],
    ['a table in a SUMMARIZE', `SELECT * FROM (SUMMARIZE ${WIDE})`, 'SUMMARIZE'],
    ['a table named by a text', `SELECT * FROM query_table('${STATIONS_TABLE}')`, 'names a table by a text'],
    ['a network that needs credentials', `SELECT * FROM wetterdienst.aemet.observation.stations`, 'needs credentials'],
  ])('refuses %s, says what to add, and asks for no values', async (_name, sql, words) => {
    const wrapper = await mountQuery()
    await run(wrapper, sql)
    expect(byId(wrapper, 'query-failure').text()).toContain(words)
    expect(valuesAsked()).toEqual([])
    expect(byId(wrapper, 'query-result').exists()).toBe(false)
  })

  // GH-4677: a date that does not exist was told as a missing time window, and the plan said that no values were asked for
  describe('a date that does not exist', () => {
    const WINDOWED = (from: string, to: string) => `SELECT s.name, w.timestamp, w.precipitation_amount
FROM ${WIDE} w
JOIN ${STATIONS_TABLE} s USING (station_id)
WHERE s.name IN ('Hamburg-Fuhlsbüttel', 'Potsdam', 'Zugspitze')
  AND w.timestamp BETWEEN '${from}' AND '${to}'
GROUP BY ALL
ORDER BY s.name`

    afterEach(async () => {
      await useNuxtApp().$i18n.setLocale('en')
    })

    it('is named in the error, with why, and not told as a missing time window', async () => {
      const wrapper = await mountQuery()
      await run(wrapper, WINDOWED('2002-08-09', '2002-08-32'))
      const failure = byId(wrapper, 'query-failure').text()
      expect(failure).toContain(`'2002-08-32' is not a date: August has 31 days.`)
      expect(failure).not.toContain('no time window')
      expect(valuesAsked()).toEqual([])
      expect(byId(wrapper, 'query-result').exists()).toBe(false)
    })

    it('has a plan that says there is none, not that the query reads the station list only', async () => {
      const wrapper = await mountQuery()
      await run(wrapper, WINDOWED('2002-08-09', '2002-08-32'))
      expect(byId(wrapper, 'query-plan-none').text()).toContain('No plan was made for this query')
      expect(byId(wrapper, 'query-plan-empty').exists()).toBe(false)
      expect(byId(wrapper, 'query-plan-values').exists()).toBe(false)
      expect(byId(wrapper, 'query-plan').text()).not.toContain('station list only')
      // a plan that is only asked for is the same
      await run(wrapper, WINDOWED('2002-08-09', '2002-08-32'), 'query-plan-only')
      expect(byId(wrapper, 'query-failure').text()).toContain(`'2002-08-32' is not a date`)
      expect(byId(wrapper, 'query-plan-values').exists()).toBe(false)
    })

    it.each([
      ['29 February of a year that is no leap year, with the year', '2023-02-01', '2023-02-29', `'2023-02-29' is not a date: February 2023 has 28 days.`],
      ['month 13', '2002-12-01', '2002-13-01', `'2002-13-01' is not a date: there is no month 13.`],
      ['day 0', '2002-08-00', '2002-08-09', `'2002-08-00' is not a date: there is no day 0.`],
      ['an hour of 25', '2002-08-09', '2002-08-09 25:00:00', `'2002-08-09 25:00:00' is not a date and time: there is no hour 25, the hours are 0 to 23.`],
      ['an hour of 24 that is not the end of the day, in its own words', '2002-08-09', '2002-08-09 24:30:00', `'2002-08-09 24:30:00' is not a date and time: 24 is only allowed as 24:00:00, the end of the day.`],
      ['a month of one digit and a day that does not exist', '2002-8-9', '2002-8-32', `'2002-8-32' is not a date: August has 31 days.`],
      ['a minute of 61', '2002-08-09', '2002-08-09 23:61:00', `'2002-08-09 23:61:00' is not a date and time: there is no minute 61, the minutes are 0 to 59.`],
      ['a second of 60', '2002-08-09', '2002-08-09 23:59:60', `'2002-08-09 23:59:60' is not a date and time: there is no second 60, the seconds are 0 to 59.`],
    ])('names %s', async (_name, from, to, words) => {
      const wrapper = await mountQuery()
      await run(wrapper, WINDOWED(from, to))
      expect(byId(wrapper, 'query-failure').text()).toContain(words)
      expect(byId(wrapper, 'query-failure').text()).not.toContain('no time window')
      expect(valuesAsked()).toEqual([])
    })

    it('writes the month in the language of the page, as Intl does', async () => {
      const wrapper = await mountQuery()
      await useNuxtApp().$i18n.setLocale('de')
      await run(wrapper, WINDOWED('2023-02-01', '2023-02-29'))
      expect(byId(wrapper, 'query-failure').text()).toContain(`'2023-02-29' ist kein Datum: Februar 2023 hat 28 Tage.`)
      await run(wrapper, WINDOWED('2002-08-09', '2002-08-32'))
      expect(byId(wrapper, 'query-failure').text()).toContain(`'2002-08-32' ist kein Datum: August hat 31 Tage.`)
      await useNuxtApp().$i18n.setLocale('pl')
      await run(wrapper, WINDOWED('2002-08-09', '2002-08-32'))
      expect(byId(wrapper, 'query-failure').text()).toContain(`'2002-08-32' nie jest datą: sierpień ma 31 dni.`)
    })

    it('still plans a leap day, and still asks for the values of a window that exists', async () => {
      const wrapper = await mountQuery()
      await run(wrapper, WINDOWED('2024-02-29', '2024-03-05'))
      expect(byId(wrapper, 'query-failure').exists()).toBe(false)
      expect(valuesAsked()).toHaveLength(1)
      expect(valuesAsked()[0]!.timestamp).toBe('2024-02-29/2024-03-05')
      expect(byId(wrapper, 'query-plan-none').exists()).toBe(false)
    })

    it('still says that a query has no time window where it has none', async () => {
      const wrapper = await mountQuery()
      await run(wrapper, `SELECT * FROM ${WIDE} WHERE station_id = '01975'`)
      expect(byId(wrapper, 'query-failure').text()).toContain('has no time window')
    })
  })

  it('tells DuckDB\'s own error for a query it cannot read, before anything is asked of the server', async () => {
    const wrapper = await mountQuery()
    await run(wrapper, `SELECT nope FROM ${STATIONS_TABLE}`)
    expect(byId(wrapper, 'query-failure').text()).toContain('DuckDB cannot read this query')
    expect(byId(wrapper, 'query-failure').text()).toContain('nope')
    // in the name the query wrote the table by, not the one DuckDB holds it under
    expect(byId(wrapper, 'query-failure').text()).toContain(`FROM ${STATIONS_TABLE}`)
    expect(byId(wrapper, 'query-failure').text()).not.toContain('"dwd"."observation"')
    expect(asked.filter(entry => entry.path === 'stations' || entry.path === 'values')).toEqual([])
  })

  it('leaves a run that was replaced while DuckDB answered: its error does not stand over the newer run\'s result', async () => {
    const wrapper = await mountQuery()
    // (the keys of the editor run it while a run is under way, which the Run button does not: it is disabled)
    const editor = byId(wrapper, 'query-editor-stand-in')
    // DuckDB is started already: a run that waited for it would leave at once
    await run(wrapper, 'SELECT 1 AS one')
    // DuckDB answers the first run's text late, with the error of a text that cannot be read
    const answer = gate()
    const check = vi.spyOn(QueryEngine.prototype, 'check').mockImplementationOnce(async () => {
      await answer.promise
      throw new Error('Parser Error: late')
    })
    await write(wrapper, 'SELECT * FROM (SELECT 1')
    await editor.trigger('keydown', { key: 'Enter', ctrlKey: true })
    await write(wrapper, `SELECT name FROM ${STATIONS_TABLE} WHERE region = 'Bayern'`)
    await editor.trigger('keydown', { key: 'Enter', ctrlKey: true })
    await vi.waitFor(() => expect(byId(wrapper, 'query-count').exists()).toBe(true), { timeout: 20_000 })
    answer.open()
    await flushPromises()
    await new Promise(resolve => setTimeout(resolve, 50))
    check.mockRestore()
    expect(byId(wrapper, 'query-failure').exists() ? byId(wrapper, 'query-failure').text() : '').toBe('')
    expect(byId(wrapper, 'query-count').text()).toBe('Rows: 1')
  })

  it('asks the editor for its suggestions again once for the keystrokes that waited for the same list (GH-4722)', async () => {
    const wrapper = await mountQuery()
    const list = gate()
    stationsGate = list.promise
    const editor = wrapper.findComponent({ name: 'QueryEditor' })
    const needs = { coverage: [], stations: [{ network: 'dwd.observation', datasets: ['daily/climate_summary'] }] }
    // a keystroke each, while the list is on its way
    for (let keystroke = 0; keystroke < 5; keystroke++)
      editor.vm.$emit('need', needs, false)
    await vi.waitFor(() => expect(asked.filter(entry => entry.path === 'stations')).toHaveLength(1))
    await flushPromises()
    expect(editorCalls.suggestAgain).toBe(0)
    list.open()
    await vi.waitFor(() => expect(editorCalls.suggestAgain).toBeGreaterThan(0))
    await flushPromises()
    expect(editorCalls.suggestAgain).toBe(1)
    expect(asked.filter(entry => entry.path === 'stations')).toHaveLength(1)
    // a keystroke after the list has come asks again, as its own batch
    editor.vm.$emit('need', needs, false)
    await vi.waitFor(() => expect(editorCalls.suggestAgain).toBe(2))
  })

  describe('the list of providers', () => {
    let engineSpy: { mockRestore: () => void } | undefined
    afterEach(() => {
      engineSpy?.mockRestore()
      engineSpy = undefined
    })

    /** Resolves when DuckDB has been started, so that what a run does next is the providers' wait and nothing else */
    function engineStarted() {
      engineSpy?.mockRestore()
      const starts: Promise<unknown>[] = []
      const original = QueryEngine.start.bind(QueryEngine)
      const spy = vi.spyOn(QueryEngine, 'start').mockImplementation((...args) => {
        const started = original(...args)
        starts.push(started)
        return started
      })
      engineSpy = spy
      return { spy, done: () => vi.waitFor(() => expect(starts.length).toBeGreaterThan(0), { timeout: 20_000 }).then(() => Promise.all(starts)) }
    }

    it('is waited for by a run that comes before it: the page says it reads the list, and the query runs once the providers are in (GH-4721)', async () => {
      const gate_ = gate()
      providersGate = gate_.promise
      const engine = engineStarted()
      const wrapper = await mountQuery(false)
      await write(wrapper, MEAN)
      await byId(wrapper, 'query-run').trigger('click')
      // DuckDB is up and the providers have not come: the run is still starting, and has refused nothing
      await engine.done()
      await new Promise(resolve => setTimeout(resolve, 100))
      expect(byId(wrapper, 'query-phase').text()).toContain('Reading the list of providers')
      expect(byId(wrapper, 'query-failure').exists()).toBe(false)
      expect(asked.filter(entry => entry.path === 'stations' || entry.path === 'values')).toEqual([])
      gate_.open()
      try {
        await vi.waitFor(() => expect(byId(wrapper, 'query-count').exists()).toBe(true), { timeout: 20_000 })
      }
      finally {
        engine.spy.mockRestore()
      }
      expect(byId(wrapper, 'query-failure').exists()).toBe(false)
      expect(byId(wrapper, 'query-count').text()).toBe('Rows: 2')
    })

    it('leaves the panel idle when the run was cancelled while DuckDB started and the providers were still on their way', async () => {
      const providers = gate()
      providersGate = providers.promise
      const engineGate = gate()
      const original = QueryEngine.start.bind(QueryEngine)
      const spy = vi.spyOn(QueryEngine, 'start').mockImplementation(async (...args) => {
        await engineGate.promise
        return original(...args)
      })
      engineSpy = spy
      const wrapper = await mountQuery(false)
      await write(wrapper, MEAN)
      await byId(wrapper, 'query-run').trigger('click')
      await vi.waitFor(() => expect(byId(wrapper, 'query-phase').text()).toContain('Starting DuckDB'))
      await byId(wrapper, 'query-cancel').trigger('click')
      expect(byId(wrapper, 'query-phase').exists()).toBe(false)
      // DuckDB is up now, and the providers are not: the cancelled run says nothing
      engineGate.open()
      await vi.waitFor(() => expect(spy).toHaveBeenCalled())
      await flushPromises()
      await new Promise(resolve => setTimeout(resolve, 100))
      expect(byId(wrapper, 'query-phase').exists()).toBe(false)
      expect(byId(wrapper, 'query-run').attributes('disabled')).toBeUndefined()
      providers.open()
    })

    it('tells a request for them that failed in the Run panel, with the way out, and asks again at the next run', async () => {
      providersStatus = 502
      const wrapper = await mountQuery(false)
      await vi.waitFor(() => expect(asked.filter(entry => entry.path === 'providers').length).toBeGreaterThan(0))
      await run(wrapper, MEAN)
      const failure = byId(wrapper, 'query-failure').text()
      expect(failure).toContain('The list of providers could not be read (')
      expect(failure).toContain('(The backend is not reachable)')
      expect(failure).toContain('Try again.')
      expect(failure).not.toContain('is not a provider')
      expect(asked.filter(entry => entry.path === 'stations' || entry.path === 'values')).toEqual([])
      const askedBefore = asked.filter(entry => entry.path === 'providers').length
      // the run asks for them again, and goes on where they come
      providersStatus = 200
      await run(wrapper, MEAN)
      expect(asked.filter(entry => entry.path === 'providers').length).toBeGreaterThan(askedBefore)
      expect(byId(wrapper, 'query-failure').exists()).toBe(false)
      expect(byId(wrapper, 'query-count').text()).toBe('Rows: 2')
    })
  })

  describe('a catalogue read that never answers (GH-5050)', () => {
    /** The clock of the deadline, which goes on by itself for what waits on it beside */
    const fakeDeadline = () => vi.useFakeTimers({ shouldAdvanceTime: true, toFake: ['setTimeout', 'clearTimeout'] })

    it.each([
      ['coverage', 'planning', (held: Promise<void> | null) => { coverageGate = held }],
      ['stations', 'stations', (held: Promise<void> | null) => { stationsGate = held }],
    ] as const)('gives up on the %s and asks for it again at the next run', async (path, _phase, hold) => {
      const wrapper = await mountQuery()
      const held = gate()
      hold(held.promise)
      fakeDeadline()
      await write(wrapper, MEAN)
      await byId(wrapper, 'query-run').trigger('click')
      await vi.waitFor(() => expect(asked.filter(entry => entry.path === path).length).toBe(1), { timeout: 20_000 })
      await vi.advanceTimersByTimeAsync(CATALOGUE_TIMEOUT_MS - 5000)
      expect(byId(wrapper, 'query-phase').exists()).toBe(true)
      await vi.advanceTimersByTimeAsync(6000)
      await flushPromises()
      expect(byId(wrapper, 'query-phase').exists()).toBe(false)
      expect(byId(wrapper, 'query-failure').text()).toContain('Request failed')
      vi.useRealTimers()
      hold(null)
      await run(wrapper, MEAN)
      expect(asked.filter(entry => entry.path === path).length).toBe(2)
      expect(byId(wrapper, 'query-failure').exists()).toBe(false)
      expect(byId(wrapper, 'query-count').text()).toBe('Rows: 2')
      held.open()
    })

    it('gives its place among the reads back, so that reads that hang do not hold the ones after them', async () => {
      const { ensureCoverage, ensureStations, catalog } = useQueryCatalog()
      await vi.waitFor(() => expect(Object.keys(catalog.value).length).toBeGreaterThan(0), { timeout: 20_000 })
      const key = Object.keys(catalog.value).find(name => name.includes('observation') && name.startsWith('dwd'))!
      const held = gate()
      stationsGate = held.promise
      fakeDeadline()
      const hung = Array.from({ length: CATALOG_REQUESTS_AT_ONCE }, (_, index) => ensureStations(key, [`daily/hung_${index}`]).then(() => 'answered', () => 'failed'))
      const behind = ensureCoverage(key).then(() => 'answered', () => 'failed')
      await vi.advanceTimersByTimeAsync(CATALOGUE_TIMEOUT_MS + 1000)
      expect(await Promise.all(hung)).toEqual(Array.from({ length: CATALOG_REQUESTS_AT_ONCE }).fill('failed'))
      expect(await behind).toBe('answered')
      held.open()
    })

    it('gives up on the list of providers, which the next run asks for again', async () => {
      const deadline = new AbortController()
      const spy = vi.spyOn(AbortSignal, 'timeout').mockReturnValue(deadline.signal)
      const held = gate()
      providersGate = held.promise
      const wrapper = await mountQuery(false)
      await write(wrapper, MEAN)
      await byId(wrapper, 'query-run').trigger('click')
      await vi.waitFor(() => expect(byId(wrapper, 'query-phase').exists()).toBe(true))
      expect(spy).toHaveBeenCalledWith(CATALOGUE_TIMEOUT_MS)
      deadline.abort(new DOMException('signal timed out', 'TimeoutError'))
      await vi.waitFor(() => expect(byId(wrapper, 'query-failure').exists()).toBe(true), { timeout: 20_000 })
      expect(byId(wrapper, 'query-failure').text()).toBe('The list of providers could not be read (Request failed). Try again.')
      spy.mockRestore()
      providersGate = null
      await run(wrapper, MEAN)
      expect(byId(wrapper, 'query-count').text()).toBe('Rows: 2')
      held.open()
    })
  })

  it('says that a statement other than a SELECT is not run, and that an extension is not there', async () => {
    const wrapper = await mountQuery()
    await run(wrapper, `DROP TABLE x`)
    expect(byId(wrapper, 'query-failure').text()).toContain('Only SELECT queries are allowed')
    await run(wrapper, `SELECT * FROM read_parquet('x.parquet')`)
    expect(byId(wrapper, 'query-failure').text()).toContain('This page loads no DuckDB extensions')
    // a paragraph of its own under DuckDB's message, which is not run on into
    expect(byId(wrapper, 'query-failure-note').text()).toBe('This page loads no DuckDB extensions, so what an extension adds (Parquet files, time zones) is not available.')
    expect(byId(wrapper, 'query-failure').findAll('p').filter(paragraph => paragraph.text().includes('parquet extension'))[0]!.text()).not.toContain('This page loads no')
  })

  it.each([
    `SELECT 'extension'::INT`,
    `SELECT extensio FROM wetterdienst.dwd.observation.stations WHERE name = 'extension'`,
  ])('adds no note to an error that only quotes the word: %s', async (sql) => {
    // DuckDB's message quotes the query and the columns it could have meant, and the word in them is the reader's own
    const wrapper = await mountQuery()
    await run(wrapper, sql)
    expect(byId(wrapper, 'query-failure').exists()).toBe(true)
    expect(byId(wrapper, 'query-failure-note').exists()).toBe(false)
  })

  it('surfaces the server\'s own refusal text of a request over its limits', async () => {
    valuesStatus = 400
    const wrapper = await mountQuery()
    await run(wrapper, MEAN)
    expect(byId(wrapper, 'query-failure').text()).toContain(`The server could not give the values of ${WIDE}`)
    expect(byId(wrapper, 'query-failure').text()).toContain('at most 500000')
    expect(byId(wrapper, 'query-result').exists()).toBe(false)
  })

  // What the plan is read from (the coverage of a network, the list of its stations) fails: the backend's own words, as the other reads of a run give them (GH-4964),
  // and not the raw message of the request, which a query that DuckDB could not run is told with
  it.each([
    ['the coverage of a network', 'coverage'],
    ['the list of its stations', 'stations'],
  ] as const)('tells %s that the backend refused by its own words, as the values of a run are told', async (_name, which) => {
    if (which === 'coverage')
      coverageStatus = 503
    else
      stationsStatus = 503
    const wrapper = await mountQuery()
    await run(wrapper, MEAN)
    const failure = byId(wrapper, 'query-failure').text()
    expect(failure).toBe('Backend error 503: The server is busy, try again in 30 seconds.')
    expect(failure).not.toContain('The query failed')
    expect(failure).not.toContain('[GET]')
    expect(byId(wrapper, 'query-result').exists()).toBe(false)
    expect(valuesAsked()).toEqual([])
    // a refusal is not kept: the next run asks again, and goes on where the backend answers
    coverageStatus = 200
    stationsStatus = 200
    await run(wrapper, MEAN)
    expect(byId(wrapper, 'query-failure').exists()).toBe(false)
    expect(byId(wrapper, 'query-count').text()).toBe('Rows: 2')
  })

  it('still tells a query that DuckDB could not run as that, with its own words', async () => {
    const wrapper = await mountQuery()
    await run(wrapper, `SELECT CAST(name AS INTEGER) FROM ${STATIONS_TABLE}`)
    const failure = byId(wrapper, 'query-failure').text()
    expect(failure).toContain('The query failed:')
    expect(failure).not.toContain('Backend error')
  })

  it('runs what the server cannot take in the browser, and says which conditions are which', async () => {
    const wrapper = await mountQuery()
    await run(wrapper, `SELECT v.temperature_air_mean_2m FROM ${WIDE} v WHERE v.station_id = '01975' AND v.timestamp BETWEEN '2020-01-01' AND '2020-01-31' AND v.temperature_air_mean_2m > 11.5`)
    expect(valuesAsked()).toHaveLength(1)
    expect(byId(wrapper, 'query-count').text()).toBe('Rows: 2')
    expect(byId(wrapper, 'query-plan-here').text()).toContain('v.temperature_air_mean_2m')
  })

  it('asks for every parameter where the query takes whole rows, and says so, with the rows of the table', async () => {
    const wrapper = await mountQuery()
    await run(wrapper, `SELECT * FROM ${WIDE} WHERE station_id = '01975' AND timestamp BETWEEN '2020-01-01' AND '2020-01-31'`)
    expect(valuesAsked().map(query => query.parameters)).toEqual(['daily/climate_summary'])
    expect(byId(wrapper, 'query-request-parameters').text()).toBe('Every parameter of the dataset (2), as the query takes whole rows or names no column')
    expect(byId(wrapper, 'query-request-rows').text()).toBe('Values: up to about 62')
    expect(byId(wrapper, 'query-request-table-rows').text()).toBe('Rows of the table: up to about 31')
    // the wide table has a column for each parameter of the dataset, the one the answer has no value of null
    const result = byId(wrapper, 'query-result')
    expect(result.findAll('thead th').map(cell => cell.text())).toEqual(['station_id', 'resolution', 'dataset', 'timestamp', 'temperature_air_mean_2m', 'precipitation_amount'])
    expect(result.findAll('tbody tr').map(row => row.findAll('td')[4]!.text())).toEqual(['11', '12', '13'])
    expect(result.findAll('tbody tr').map(row => row.findAll('td')[5]!.text())).toEqual(['', '', ''])
  })

  it('asks for the one parameter a long query names, and gives the long rows with their flags', async () => {
    const wrapper = await mountQuery()
    await run(wrapper, `SELECT parameter, quality_flags, value FROM ${WIDE}.long WHERE station_id = '01975' AND timestamp BETWEEN '2020-01-01' AND '2020-01-31' AND parameter = 'temperature_air_mean_2m' ORDER BY timestamp`)
    expect(valuesAsked().map(query => query.parameters)).toEqual(['daily/climate_summary/temperature_air_mean_2m'])
    expect(byId(wrapper, 'query-result').findAll('thead th').map(cell => cell.text())).toEqual(['parameter', 'quality_flags', 'value'])
    expect(byId(wrapper, 'query-count').text()).toBe('Rows: 3')
  })
})

describe('the views of the result', () => {
  it('is the table first, and has the chart and the columns beside it', async () => {
    const wrapper = await mountQuery()
    await run(wrapper, MEAN)
    const views = byId(wrapper, 'query-views')
    expect(views.findAll('[role="tab"]').map(tab => [tab.text(), tab.attributes('aria-selected')])).toEqual([['Table', 'true'], ['Chart', 'false'], ['Columns', 'false']])
    expect(byId(wrapper, 'query-result').isVisible()).toBe(true)
    expect(byId(wrapper, 'query-chart').exists()).toBe(false)
    expect(byId(wrapper, 'query-columns').exists()).toBe(false)
  })

  it('draws bars of a text and a number, in the units of the parameter the column is of, and fetches nothing for it', async () => {
    const wrapper = await mountQuery()
    await run(wrapper, `SELECT s.name, round(avg(w.temperature_air_mean_2m), 1) AS temperature_air_mean_2m FROM ${WIDE} w JOIN ${STATIONS_TABLE} s USING (station_id) WHERE s.name IN ('Hamburg-Fuhlsbüttel', 'Potsdam') AND w.timestamp BETWEEN '2020-01-01' AND '2020-01-31' GROUP BY ALL ORDER BY s.name`)
    const before = asked.length
    await openView(wrapper, 'chart')
    await vi.waitFor(() => expect(echarts.option).not.toBeNull())
    expect(echarts.option!.series[0]).toMatchObject({ type: 'bar', data: [12, 22] })
    expect(echarts.option!.xAxis).toMatchObject({ type: 'category', data: ['Hamburg-Fuhlsbüttel', 'Potsdam'], name: 'name' })
    expect(echarts.option!.yAxis.name).toBe('temperature_air_mean_2m (°C)')
    expect(byId(wrapper, 'query-chart-stage').attributes('aria-label')).toBe('Bar chart of temperature_air_mean_2m for each name')
    expect(asked.length).toBe(before)
  })

  it('draws a line for each station of a result over time, and says nothing is left out where nothing is', async () => {
    const wrapper = await mountQuery()
    await run(wrapper, SERIES)
    await openView(wrapper, 'chart')
    await vi.waitFor(() => expect(echarts.option?.series?.length).toBe(2))
    expect(echarts.option!.xAxis).toMatchObject({ type: 'time', name: 'timestamp' })
    expect(echarts.option!.series.map((line: { name: string }) => line.name)).toEqual(['01975', '03987'])
    expect(echarts.option!.series[0].data).toEqual([[Date.UTC(2020, 0, 1), 11], [Date.UTC(2020, 0, 2), 12], [Date.UTC(2020, 0, 3), 13]])
    expect(byId(wrapper, 'query-chart-notes').exists()).toBe(false)
  })

  it('says why a result has no chart', async () => {
    const wrapper = await mountQuery()
    await run(wrapper, `SELECT station_id, name FROM ${STATIONS_TABLE} WHERE region = 'Bayern'`)
    await openView(wrapper, 'chart')
    expect(byId(wrapper, 'query-chart-none').text()).toContain('has no column of numbers')
    expect(byId(wrapper, 'query-chart-stage').exists()).toBe(false)
  })

  it('asks DuckDB for the statistics of the columns when the view is opened, once for a result, and not at a run', async () => {
    const summarize = vi.spyOn(QueryEngine.prototype, 'summarize')
    const wrapper = await mountQuery()
    await run(wrapper, SERIES)
    await run(wrapper, SERIES)
    expect(summarize).not.toHaveBeenCalled()
    await openView(wrapper, 'columns')
    await vi.waitFor(() => expect(byId(wrapper, 'query-column-card').exists()).toBe(true))
    expect(summarize).toHaveBeenCalledTimes(1)
    const cards = byId(wrapper, 'query-columns').findAll('[data-testid="query-column-card"]')
    expect(cards.map(card => card.find('h3').text())).toEqual(['timestamp TIMESTAMP', 'station_id VARCHAR', 'temperature_air_mean_2m DOUBLE'])
    expect(cards[2]!.text()).toContain('Rows')
    expect(cards[2]!.text()).toContain('6')
    expect(cards[2]!.text()).toContain('Mean')
    expect(cards[1]!.text()).not.toContain('Mean')
    // back and forth: the result is the same, so DuckDB is not asked again
    await openView(wrapper, 'table')
    await openView(wrapper, 'columns')
    expect(summarize).toHaveBeenCalledTimes(1)
    summarize.mockRestore()
  })

  /** A picker of the chart settings, by what it is for: the component Nuxt UI makes of it */
  const picker = (wrapper: Wrapper, id: string) => {
    const element = wrapper.find(`[data-testid="${id}"]`).element
    const found = [...wrapper.findAllComponents({ name: 'USelect' }), ...wrapper.findAllComponents({ name: 'USelectMenu' })]
    return found.find(component => component.element === element) ?? found.find(component => component.element.contains(element))!
  }
  const pick = async (wrapper: Wrapper, id: string, value: unknown) => {
    picker(wrapper, id).vm.$emit('update:modelValue', value)
    await flushPromises()
  }
  const openChart = async (wrapper: Wrapper, sql: string) => {
    await run(wrapper, sql)
    await openView(wrapper, 'chart')
    await vi.waitFor(() => expect(echarts.option).not.toBeNull())
    await flushPromises()
  }

  it('starts the pickers of the chart on the automatic choice, and draws what is picked', async () => {
    const wrapper = await mountQuery()
    echarts.option = null
    await openChart(wrapper, SERIES)
    expect(picker(wrapper, 'query-chart-type').props('modelValue')).toBe('line')
    expect(picker(wrapper, 'query-chart-x').props('modelValue')).toBe('timestamp')
    expect(picker(wrapper, 'query-chart-y').props('modelValue')).toEqual(['temperature_air_mean_2m'])
    expect(picker(wrapper, 'query-chart-split').props('modelValue')).toBe('all')
    expect(byId(wrapper, 'query-chart-reset').exists()).toBe(false)
    expect(echarts.option!.series.map((line: { name: string }) => line.name)).toEqual(['01975', '03987'])
    // split by none: one line, and the way back to the automatic choice is offered
    await pick(wrapper, 'query-chart-split', 'none')
    await vi.waitFor(() => expect(echarts.option!.series).toHaveLength(1))
    expect(byId(wrapper, 'query-chart-reset').exists()).toBe(true)
    // the type: bars of the times, a bar for each row, on the time axis of the lines (to scale, in the order of the time: the two
    // stations' rows of a day are side by side)
    await pick(wrapper, 'query-chart-type', 'bar')
    await vi.waitFor(() => expect(echarts.option!.series[0].type).toBe('bar'))
    expect(echarts.option!.xAxis.type).toBe('time')
    const day = (n: number) => Date.UTC(2020, 0, n)
    expect(echarts.option!.series[0].data).toEqual([[day(1), 11], [day(1), 21], [day(2), 12], [day(2), 22], [day(3), 13], [day(3), 23]])
    // x and y: the station ids on the x axis, the one number chosen of the numbers there are
    await pick(wrapper, 'query-chart-x', 'station_id')
    await vi.waitFor(() => expect(echarts.option!.xAxis.name).toBe('station_id'))
    expect(echarts.option!.series[0].data).toEqual([11, 12, 13, 21, 22, 23])
    expect(picker(wrapper, 'query-chart-y').props('modelValue')).toEqual(['temperature_air_mean_2m'])
  })

  it('says why the type cannot draw the column chosen, and draws again when the choice is mended', async () => {
    const wrapper = await mountQuery()
    await openChart(wrapper, SERIES)
    await pick(wrapper, 'query-chart-x', 'station_id')
    expect(byId(wrapper, 'query-chart-none').text()).toContain('Lines need a time, a date or a number on the x axis')
    await pick(wrapper, 'query-chart-type', 'scatter')
    expect(byId(wrapper, 'query-chart-none').text()).toContain('Points need a number on the x axis')
    await pick(wrapper, 'query-chart-y', [])
    expect(byId(wrapper, 'query-chart-none').text()).toContain('Choose at least one column of numbers')
    await pick(wrapper, 'query-chart-type', 'bar')
    echarts.option = null
    await pick(wrapper, 'query-chart-y', ['temperature_air_mean_2m'])
    expect(byId(wrapper, 'query-chart-none').exists()).toBe(false)
    // drawn again, in the stage that came back with the chart
    await vi.waitFor(() => expect(echarts.option?.series[0].type).toBe('bar'))
  })

  it('keeps what is picked for a result while its columns are the same, and takes the automatic choice back when a query has other columns', async () => {
    const wrapper = await mountQuery()
    await openChart(wrapper, SERIES)
    await pick(wrapper, 'query-chart-split', 'none')
    await pick(wrapper, 'query-chart-type', 'bar')
    // the same query again: the same columns, the same choice
    await run(wrapper, SERIES)
    expect(picker(wrapper, 'query-chart-type').props('modelValue')).toBe('bar')
    expect(picker(wrapper, 'query-chart-split').props('modelValue')).toBe('none')
    // another query with the same columns keeps it, one with other columns does not
    await run(wrapper, SERIES.replace('ORDER BY 2, 1', 'ORDER BY 1, 2'))
    expect(picker(wrapper, 'query-chart-type').props('modelValue')).toBe('bar')
    await run(wrapper, MEAN)
    expect(picker(wrapper, 'query-chart-type').props('modelValue')).toBe('bar')
    expect(picker(wrapper, 'query-chart-x').props('modelValue')).toBe('name')
    expect(picker(wrapper, 'query-chart-y').props('modelValue')).toEqual(['mean'])
    expect(byId(wrapper, 'query-chart-reset').exists()).toBe(false)
    // and back to the first columns: the pick was not kept
    await run(wrapper, SERIES)
    expect(picker(wrapper, 'query-chart-type').props('modelValue')).toBe('line')
    expect(picker(wrapper, 'query-chart-split').props('modelValue')).toBe('all')
  })

  it('takes the reader back to the automatic choice on its button', async () => {
    const wrapper = await mountQuery()
    await openChart(wrapper, SERIES)
    await pick(wrapper, 'query-chart-split', 'none')
    await pick(wrapper, 'query-chart-type', 'bar')
    await byId(wrapper, 'query-chart-reset').trigger('click')
    await flushPromises()
    expect(picker(wrapper, 'query-chart-type').props('modelValue')).toBe('line')
    expect(picker(wrapper, 'query-chart-split').props('modelValue')).toBe('all')
    expect(byId(wrapper, 'query-chart-reset').exists()).toBe(false)
  })

  it('offers the text columns beside the x axis to split by, all of them first and none last, and any column as x', async () => {
    const wrapper = await mountQuery()
    await openChart(wrapper, SERIES)
    expect(picker(wrapper, 'query-chart-split').props('items')).toEqual([{ label: 'All text columns (default)', value: 'all' }, { label: 'station_id', value: 'column:station_id' }, { label: 'None', value: 'none' }])
    expect(picker(wrapper, 'query-chart-x').props('items').map((item: { value: string }) => item.value)).toEqual(['timestamp', 'station_id', 'temperature_air_mean_2m'])
    expect(picker(wrapper, 'query-chart-type').props('items').map((item: { label: string }) => item.label)).toEqual(['Lines', 'Bars', 'Points'])
    // the numbers but the x axis
    expect(picker(wrapper, 'query-chart-y').props('items').map((item: { value: string }) => item.value)).toEqual(['temperature_air_mean_2m'])
    await pick(wrapper, 'query-chart-x', 'temperature_air_mean_2m')
    expect(picker(wrapper, 'query-chart-y').props('items')).toEqual([])
  })

  it('writes the statistics of an integer column with no thousands separator, and counts the different values exactly', async () => {
    const wrapper = await mountQuery()
    await run(wrapper, `SELECT 2019 AS year, 1234.5 AS amount, i % 3 AS rest FROM range(6) t(i) UNION ALL SELECT 2020, 99999.5, 7`)
    await openView(wrapper, 'columns')
    await vi.waitFor(() => expect(byId(wrapper, 'query-column-card').exists()).toBe(true))
    const cards = byId(wrapper, 'query-columns').findAll('[data-testid="query-column-card"]')
    const facts = (card: (typeof cards)[number]) => Object.fromEntries(card.findAll('dt').map((term, index) => [term.text(), card.findAll('dd')[index]!.text()]))
    expect(facts(cards[0]!)).toMatchObject({ Smallest: '2019', Largest: '2020' })
    expect(facts(cards[0]!).Mean).toBe('2019.143')
    // the decimals of an amount keep it, and the rows and the different values are counted
    expect(facts(cards[1]!).Largest).toBe('99,999.5')
    expect(facts(cards[2]!)['Different values']).toBe('4')
    expect(cards[2]!.text()).not.toContain('≈')
  })

  it('says when the y axis has more number columns than a chart draws, and writes a null series in the language', async () => {
    const wrapper = await mountQuery()
    const many = Array.from({ length: 20 }, (_, index) => `i + ${index} AS c${index}`).join(', ')
    await openChart(wrapper, `SELECT i AS n, ${many} FROM range(5) t(i)`)
    expect(byId(wrapper, 'query-chart-notes').text()).toContain('The chart draws the first 12 of 20 number columns.')
    expect(echarts.option!.series).toHaveLength(12)
    await run(wrapper, `SELECT CAST(NULL AS VARCHAR) AS who, DATE '2020-01-01' + CAST(i AS INTEGER) AS d, i AS n FROM range(3) t(i) UNION ALL SELECT '', DATE '2020-01-01', 7`)
    expect(byId(wrapper, 'query-failure').exists() ? byId(wrapper, 'query-failure').text() : '').toBe('')
    await vi.waitFor(() => expect(echarts.option!.series.map((line: { name: string }) => line.name).sort()).toEqual(['(no value)', 'n']))
  })

  it('shows a decimal of 20 digits and a BIGINT past 2^53 as DuckDB writes them, in the table', async () => {
    const wrapper = await mountQuery()
    await run(wrapper, `SELECT 12345678901234567.891::DECIMAL(38,3) AS d, 9007199254740993::BIGINT AS b, 1.5::DECIMAL(9,2) AS ok`)
    expect(byId(wrapper, 'query-result').findAll('tbody td').map(cell => cell.text())).toEqual(['12345678901234567.891', '9007199254740993', '1.5'])
    await openView(wrapper, 'columns')
    await vi.waitFor(() => expect(byId(wrapper, 'query-column-card').exists()).toBe(true))
    const cards = byId(wrapper, 'query-columns').findAll('[data-testid="query-column-card"]')
    expect(cards[0]!.text()).toContain('12345678901234567.891')
    expect(cards[1]!.text()).toContain('9007199254740993')
  })

  it('moves between the views with the arrow keys, as a set of tabs does', async () => {
    const wrapper = await mountQuery()
    await run(wrapper, MEAN)
    const views = byId(wrapper, 'query-views')
    await views.trigger('keydown', { key: 'ArrowRight' })
    expect(byId(wrapper, 'query-view-chart').attributes('aria-selected')).toBe('true')
    await views.trigger('keydown', { key: 'End' })
    expect(byId(wrapper, 'query-view-columns').attributes('aria-selected')).toBe('true')
    await views.trigger('keydown', { key: 'ArrowRight' })
    expect(byId(wrapper, 'query-view-table').attributes('aria-selected')).toBe('true')
    await views.trigger('keydown', { key: 'ArrowLeft' })
    expect(byId(wrapper, 'query-view-columns').attributes('aria-selected')).toBe('true')
  })
})

// A list of providers or a network's datasets that could not be read is told so, with a Retry, and not as "Nothing matches." or as datasets that are still being read (GH-4866)
describe('the tables of the query page, where they could not be read', () => {
  const TABLES = 'The tables could not be loaded.'
  const DATASETS = 'The datasets of this network could not be loaded.'

  async function openNetwork(wrapper: Wrapper) {
    const tree = byId(wrapper, 'query-tree')
    await tree.findAll('button').find(button => button.text().startsWith('dwd'))!.trigger('click')
    await tree.findAll('button').find(button => button.text().startsWith('observation'))!.trigger('click')
    return tree
  }

  it('says that they could not be loaded, not that nothing matches, and reads them again on Retry', async () => {
    providersStatus = 502
    const wrapper = await mountQuery(false)
    await vi.waitFor(() => expect(byId(wrapper, 'query-tables-failed-text').text()).toBe(TABLES))
    expect(wrapper.text()).not.toContain('Nothing matches.')
    providersStatus = 200
    ;(byId(wrapper, 'query-tables-retry').element as HTMLElement).focus()
    await byId(wrapper, 'query-tables-retry').trigger('click')
    await vi.waitFor(() => expect(byId(wrapper, 'query-tree').text()).toContain('dwd'))
    expect(byId(wrapper, 'query-tables-failed').exists()).toBe(false)
    // the button went with its notice: the focus is on the filter of the tables
    await vi.waitFor(() => expect(document.activeElement).toBe(byId(wrapper, 'query-filter').element.querySelector('input') ?? byId(wrapper, 'query-filter').element))
  })

  it('reads them again when the connection returns', async () => {
    providersStatus = 502
    const wrapper = await mountQuery(false)
    await vi.waitFor(() => expect(byId(wrapper, 'query-tables-failed').exists()).toBe(true))
    providersStatus = 200
    window.dispatchEvent(new Event('online'))
    await vi.waitFor(() => expect(byId(wrapper, 'query-tree').text()).toContain('dwd'))
  })

  it('says they are being read while the list is on its way', async () => {
    const providers = gate()
    providersGate = providers.promise
    const wrapper = await mountQuery(false)
    await vi.waitFor(() => expect(byId(wrapper, 'query-tree').text()).toContain('Reading the tables…'))
    expect(wrapper.text()).not.toContain('Nothing matches.')
    providers.open()
    await vi.waitFor(() => expect(byId(wrapper, 'query-tree').text()).toContain('dwd'))
  })

  it('says that a network\'s datasets could not be loaded, and reads them again on Retry', async () => {
    coverageStatus = 503
    const wrapper = await mountQuery()
    const tree = await openNetwork(wrapper)
    await vi.waitFor(() => expect(byId(wrapper, 'query-datasets-failed').text()).toContain(DATASETS))
    expect(tree.text()).not.toContain('Reading the datasets')
    coverageStatus = 200
    await byId(wrapper, 'query-datasets-retry').trigger('click')
    await vi.waitFor(() => expect(tree.text()).toContain('daily.climate_summary'))
    expect(byId(wrapper, 'query-datasets-failed').exists()).toBe(false)
  })

  it('keeps the focus on the datasets\' Retry that fails too, hands it to the network where it works, and asks again when the connection returns', async () => {
    coverageStatus = 503
    const wrapper = await mountQuery()
    await openNetwork(wrapper)
    await vi.waitFor(() => expect(byId(wrapper, 'query-datasets-failed').exists()).toBe(true))
    const button = byId(wrapper, 'query-datasets-retry').element as HTMLElement
    button.focus()
    await byId(wrapper, 'query-datasets-retry').trigger('click')
    await vi.waitFor(() => expect(button.getAttribute('aria-busy')).toBeNull())
    expect(byId(wrapper, 'query-datasets-retry').element).toBe(button)
    expect(document.activeElement).toBe(button)
    coverageStatus = 200
    window.dispatchEvent(new Event('online'))
    await vi.waitFor(() => expect(byId(wrapper, 'query-datasets-failed').exists()).toBe(false))
    await vi.waitFor(() => expect(document.activeElement?.getAttribute('data-network')).toContain('observation'))
  })
})
