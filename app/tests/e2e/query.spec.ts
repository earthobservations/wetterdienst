import type { Page } from '@playwright/test'
import type { Handlers } from './accessibility/mock-backend'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'
import { ApiFailure, STATIONS as DAILY_STATIONS, defaultHandlers, mockBackend } from './accessibility/mock-backend'
import { gotoWaitsForHydration } from './hydration'

// The Query page (GH-4554), by its main path in a browser, with DuckDB-wasm itself: a query is written, the plan names the one request
// it will make, the values come, the query runs on them in the browser and the result is exported. The REST API is the accessibility
// spec's mock (answered in the browser, so nothing here reaches a provider) with a `values` of a few known rows, and the page is held
// to what it promises: the server is asked for the requests of the plan and nothing else, and no request leaves the page for any other
// host (DuckDB-wasm fetches the extensions it lacks from extensions.duckdb.org, and the page loads none).

// the server's page is on the screen before the script has taken it over (GH-4668): `goto` returns when it has
gotoWaitsForHydration(test)

const en = JSON.parse(readFileSync(fileURLToPath(new URL('../../i18n/locales/en.json', import.meta.url)), 'utf-8'))

const WIDE = 'wetterdienst.dwd.observation.daily.climate_summary'
const STATIONS = 'wetterdienst.dwd.observation.stations'
const MEAN = `SELECT s.name, round(avg(w.temperature_air_mean_2m), 1) AS mean
FROM ${WIDE} w
JOIN ${STATIONS} s USING (station_id)
WHERE s.name IN ('Donaueschingen (Landeplatz)', 'Großenkneten')
  AND w.timestamp BETWEEN '2026-09-01' AND '2026-09-30'
GROUP BY ALL
ORDER BY s.name`
// a result over time, a line for each station
const SERIES = `SELECT w.timestamp, w.station_id, w.temperature_air_mean_2m
FROM ${WIDE} w
WHERE w.station_id IN ('00011', '00044') AND w.timestamp BETWEEN '2026-09-01' AND '2026-09-30'
ORDER BY 2, 1`

interface Seen {
  /** The requests of `GET /api/values` the page made, by their query */
  values: Record<string, string>[]
  /** Every request the page made to a host that is not the app's */
  foreign: string[]
  /** The messages of the console that name the extensions' host or a Content-Security-Policy */
  policy: string[]
}

async function open(page: Page, baseURL: string, path = '/query', handlers: Handlers = {}): Promise<Seen> {
  const seen: Seen = { values: [], foreign: [], policy: [] }
  const origin = new URL(baseURL).origin
  page.on('request', (request) => {
    if (!request.url().startsWith(origin) && !/^(?:data|blob):/.test(request.url()))
      seen.foreign.push(request.url())
  })
  page.on('console', (message) => {
    if (/extensions\.duckdb\.org|content security policy/i.test(message.text()))
      seen.policy.push(message.text())
  })
  const defaults = defaultHandlers()
  await page.context().addCookies([{ name: 'wd_lang_pick', value: 'en', url: baseURL }])
  await mockBackend(page, baseURL, {
    // two stations, three days each: the means are 11 and 22
    values: (url) => {
      seen.values.push(Object.fromEntries(url.searchParams))
      const stations = (url.searchParams.get('stations') ?? '').split(',')
      const values = stations.flatMap((station_id, index) => [1, 2, 3].map(day => ({
        station_id,
        resolution: 'daily',
        dataset: 'climate_summary',
        parameter: 'temperature_air_mean_2m',
        timestamp: `2026-09-0${day}T00:00:00.000000+00:00`,
        value: (index + 1) * 10 + day - 1 + (index === 0 ? 0 : 1),
        quality_flags: null,
      })))
      return {
        metadata: { provider: { name_local: 'Deutscher Wetterdienst', license: { spdx_id: 'CC-BY-4.0', name: 'Creative Commons Attribution 4.0 International', url: 'https://creativecommons.org/licenses/by/4.0/' }, attribution: 'Source: Deutscher Wetterdienst' }, warnings: [] },
        values,
      }
    },
    version: defaults.version!,
    ...handlers,
  })
  await page.goto(path)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(en.queryPage.title)
  return seen
}

async function write(page: Page, sql: string) {
  await page.locator('.cm-content').click()
  await page.keyboard.press('ControlOrMeta+a')
  await page.keyboard.insertText(sql)
}

async function run(page: Page, sql: string, button = 'query-run') {
  await write(page, sql)
  await page.getByTestId(button).click()
  await expect(page.getByTestId('query-phase')).toHaveCount(0, { timeout: 60_000 })
}

test.describe('the query page on a wide screen', () => {
  // DuckDB-wasm is started in the page, which a dev server compiles for the first run
  test.describe.configure({ timeout: 120_000 })
  test.use({ viewport: { width: 1280, height: 900 } })

  test('runs the query of the example: the plan names the request, the values come, the browser does the rest', async ({ page, baseURL }) => {
    const seen = await open(page, baseURL!)
    // the query the page starts with is the issue's example (of DWD's real stations, which the mock does not list)
    await expect(page.locator('.cm-content')).toContainText('GROUP BY ALL')
    await write(page, MEAN)
    await page.getByTestId('query-run').click()
    await expect(page.getByTestId('query-count')).toHaveText('Rows: 2', { timeout: 60_000 })
    expect(seen.values).toHaveLength(1)
    // the stations the names gave, from the list read whole; the parameter and the window from the conditions
    expect(seen.values[0]).toMatchObject({
      provider: 'dwd',
      network: 'observation',
      parameters: 'daily/climate_summary/temperature_air_mean_2m',
      stations: '00011,00044',
      timestamp: '2026-09-01/2026-09-30',
      shape: 'long',
    })
    const plan = page.getByTestId('query-plan')
    await expect(page.getByTestId('query-request-url')).toContainText('/api/values?provider=dwd&network=observation&parameters=daily/climate_summary/temperature_air_mean_2m&stations=00011,00044')
    await expect(plan).toContainText('Stations: 2, parameters: 1')
    await expect(page.getByTestId('query-plan-values')).toContainText('s.name IN (\'Donaueschingen (Landeplatz)\', \'Großenkneten\')')
    await expect(page.getByTestId('query-plan-values')).toContainText('w.timestamp 2026-09-01')
    // the parameter is the one the query names as a column
    await expect(page.getByTestId('query-request-parameters')).toHaveText('Parameters asked for: temperature_air_mean_2m')
    await expect(page.getByTestId('query-request-table')).toHaveText(WIDE)
    const rows = await page.getByTestId('query-result').locator('tbody tr').evaluateAll(trs => trs.map(tr => [...tr.querySelectorAll('td')].map(td => td.textContent?.trim())))
    expect(rows).toEqual([['Donaueschingen (Landeplatz)', '11'], ['Großenkneten', '22']])
    // whose data it is, and what was done to it
    await expect(page.getByTestId('query-credit')).toContainText('Source: Deutscher Wetterdienst')
    await expect(page.getByTestId('query-credit')).toContainText('Creative Commons Attribution 4.0 International')
  })

  // a start of the engine whose files cannot be loaded answers nothing: they are read first, and the page says what failed (GH-5254)
  for (const [file, pattern] of [['module', /duckdb-eh[^/]*\.wasm/], ['worker', /duckdb-browser-eh\.worker[^/]*\.js(?!\?)/]] as const) {
    test(`says that DuckDB could not be started where its ${file} does not arrive, and starts it at the next run`, async ({ page, baseURL }) => {
      await open(page, baseURL!)
      await page.route(pattern, route => route.abort())
      await write(page, MEAN)
      await page.getByTestId('query-run').click()
      await expect(page.getByText(/DuckDB could not be started/)).toBeVisible({ timeout: 60_000 })
      await page.unroute(pattern)
      await page.getByTestId('query-run').click()
      await expect(page.getByTestId('query-phase')).toHaveCount(0, { timeout: 60_000 })
      await expect(page.getByRole('table').first()).toBeVisible()
    })
  }

  test('is run by Ctrl+Enter or Cmd+Enter from the editor', async ({ page, baseURL }) => {
    const seen = await open(page, baseURL!)
    await write(page, MEAN)
    await page.keyboard.press('ControlOrMeta+Enter')
    await expect(page.getByTestId('query-count')).toHaveText('Rows: 2', { timeout: 60_000 })
    expect(seen.values).toHaveLength(1)
  })

  test('shows the plan and asks for no values on Plan', async ({ page, baseURL }) => {
    const seen = await open(page, baseURL!)
    await write(page, MEAN)
    await page.getByTestId('query-plan-only').click()
    await expect(page.getByTestId('query-request-url')).toBeVisible({ timeout: 60_000 })
    await expect(page.getByTestId('query-request-rows')).toContainText('Values: up to about')
    expect(seen.values).toEqual([])
    await expect(page.getByTestId('query-result')).toHaveCount(0)
  })

  test('refuses a query with no window or no stations with the way to write one, and asks for no values', async ({ page, baseURL }) => {
    const seen = await open(page, baseURL!)
    await run(page, `SELECT * FROM ${WIDE} WHERE station_id = '00011'`)
    await expect(page.getByTestId('query-failure')).toContainText('has no time window')
    await expect(page.getByTestId('query-failure')).toContainText('timestamp BETWEEN')
    await run(page, `SELECT * FROM ${WIDE} WHERE timestamp BETWEEN '2026-09-01' AND '2026-09-30'`)
    await expect(page.getByTestId('query-failure')).toContainText('has no condition that names stations')
    expect(seen.values).toEqual([])
  })

  test('names a date that does not exist, not a missing window, and has no plan that reads the station list only (GH-4677)', async ({ page, baseURL }) => {
    const seen = await open(page, baseURL!)
    await run(page, `SELECT s.name, w.timestamp, w.temperature_air_mean_2m
FROM ${WIDE} w
JOIN ${STATIONS} s USING (station_id)
WHERE s.name IN ('Donaueschingen (Landeplatz)', 'Großenkneten')
  AND w.timestamp BETWEEN '2002-08-09' AND '2002-08-32'
GROUP BY ALL
ORDER BY s.name`)
    await expect(page.getByTestId('query-failure')).toContainText(`'2002-08-32' is not a date: August has 31 days.`)
    await expect(page.getByTestId('query-failure')).not.toContainText('no time window')
    await expect(page.getByTestId('query-plan-none')).toBeVisible()
    await expect(page.getByTestId('query-plan-values')).toHaveCount(0)
    await run(page, `SELECT * FROM ${WIDE} WHERE station_id = '00011' AND timestamp BETWEEN '2023-02-01' AND '2023-02-29'`)
    await expect(page.getByTestId('query-failure')).toContainText(`'2023-02-29' is not a date: February 2023 has 28 days.`)
    expect(seen.values).toEqual([])
  })

  test('runs a station list query with no values asked for, and a condition the browser applies says so', async ({ page, baseURL }) => {
    const seen = await open(page, baseURL!)
    await run(page, `SELECT name, elevation FROM ${STATIONS} WHERE region = 'Bayern' ORDER BY name`)
    await expect(page.getByTestId('query-count')).toHaveText('Rows: 2')
    await expect(page.getByTestId('query-plan-values')).toContainText('No values are asked for')
    await expect(page.getByTestId('query-plan-here')).toContainText('stations.region')
    expect(seen.values).toEqual([])
  })

  test('tells DuckDB\'s error for a query it cannot read, before anything is asked of the server', async ({ page, baseURL }) => {
    const seen = await open(page, baseURL!)
    await run(page, `SELECT nope FROM ${STATIONS}`)
    await expect(page.getByTestId('query-failure')).toContainText('DuckDB cannot read this query')
    await expect(page.getByTestId('query-failure')).toContainText('nope')
    await expect(page.getByTestId('query-failure')).toContainText(`FROM ${STATIONS}`)
    expect(seen.values).toEqual([])
  })

  test('loads no extension and reaches no file or address: no request leaves the page, and Parquet and a remote file are refused', async ({ page, baseURL }) => {
    const seen = await open(page, baseURL!)
    await run(page, `SELECT * FROM read_parquet('x.parquet')`)
    await expect(page.getByTestId('query-failure')).toContainText('parquet extension')
    await expect(page.getByTestId('query-failure')).toContainText('This page loads no DuckDB extensions')
    await expect(page.getByTestId('query-failure-note')).toHaveText(/^This page loads no DuckDB extensions/)
    await run(page, `SELECT * FROM read_csv('https://example.com/a.csv')`)
    await expect(page.getByTestId('query-failure')).toContainText('disabled by configuration')
    await run(page, `SELECT year(TIMESTAMPTZ '2020-01-01 00:00:00+00') AS y`)
    await expect(page.getByTestId('query-failure')).toContainText('extension')
    // a whole run, so that the database was started, loaded and queried: still no request to anywhere but the app
    await run(page, MEAN)
    await expect(page.getByTestId('query-count')).toHaveText('Rows: 2')
    expect(seen.foreign).toEqual([])
    expect(seen.policy).toEqual([])
  })

  test('exports the result as CSV, with the credit before the header', async ({ page, baseURL }) => {
    await open(page, baseURL!)
    await run(page, MEAN)
    await expect(page.getByTestId('query-count')).toHaveText('Rows: 2')
    const [download] = await Promise.all([page.waitForEvent('download'), page.getByTestId('query-export-csv').click()])
    expect(download.suggestedFilename()).toBe('wetterdienst-query.csv')
    const csv = readFileSync(await download.path(), 'utf-8')
    expect(csv).toBe([
      '# Source: Deutscher Wetterdienst',
      '# Licence: Creative Commons Attribution 4.0 International (https://creativecommons.org/licenses/by/4.0/)',
      `# ${en.processingNote.base}`,
      'name,mean',
      'Donaueschingen (Landeplatz),11.0',
      'Großenkneten,22.0',
      '',
    ].join('\n'))
  })

  test('suggests the names of the tables, the columns with their units, the parameters of a long table and the names of the stations', async ({ page, baseURL }) => {
    await open(page, baseURL!)
    const list = page.locator('.cm-tooltip-autocomplete')
    await write(page, 'SELECT * FROM wetterdienst.dwd.observation.')
    await page.keyboard.press('Control+Space')
    await expect(list).toContainText('daily')
    await expect(list).toContainText('stations')
    await write(page, `SELECT * FROM ${WIDE}.`)
    await page.keyboard.press('Control+Space')
    await expect(list).toContainText('long')
    // the parameters of a wide table are its columns, with the unit of the coverage and the words of the glossary
    await write(page, `SELECT w.temperature_air_m FROM ${WIDE} w`)
    await page.keyboard.press('ControlOrMeta+Home')
    for (let step = 0; step < 'SELECT w.temperature_air_m'.length; step++)
      await page.keyboard.press('ArrowRight')
    await page.keyboard.press('Control+Space')
    await expect(list.locator('li').first()).toContainText('temperature_air_max_2m')
    await expect(list.locator('li', { hasText: 'temperature_air_max_2m' }).locator('.cm-completionDetail')).toHaveText('°C')
    await expect(page.locator('.cm-completionInfo')).toContainText('Maximum air temperature at 2 m height.')
    // and it is seen: nothing clips it or lies over it (the tooltip once had `overflow: hidden`, which hid it)
    const covered = await page.locator('.cm-completionInfo').evaluate((info) => {
      const box = info.getBoundingClientRect()
      return !info.contains(document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2))
    })
    expect(covered).toBe(false)
    await page.keyboard.press('Escape')
    // the columns a row is of come with the parameters
    await write(page, `SELECT w. FROM ${WIDE} w`)
    await page.keyboard.press('ControlOrMeta+Home')
    for (let step = 0; step < 'SELECT w.'.length; step++)
      await page.keyboard.press('ArrowRight')
    await page.keyboard.press('Control+Space')
    await expect(list).toContainText('timestamp')
    await expect(list).toContainText('precipitation_height')
    await page.keyboard.press('Escape')
    await write(page, `SELECT * FROM ${WIDE}.long WHERE parameter = 'temperature_air_m`)
    await page.keyboard.press('Control+Space')
    await expect(list.locator('li').first()).toContainText('temperature_air_max_2m')
    await write(page, `SELECT * FROM ${STATIONS} s WHERE s.name = 'Gro`)
    await page.keyboard.press('Control+Space')
    await expect(list).toContainText('Großenkneten')
    await page.keyboard.press('Escape')
    await expect(list).toHaveCount(0)
  })

  test('suggests the stations of the dataset the query reads, and follows the dataset when the FROM changes (GH-4702)', async ({ page, baseURL }) => {
    // the hourly list has a station that the daily one (the network's default dataset) has not, and lacks the daily ones
    const hourly = [{ ...DAILY_STATIONS[0]!, station_id: '04911', name: 'Albrechtsburg-Stundenmess', region: 'Sachsen' }]
    const hourlyList = (() => {
      let release!: () => void
      const held = new Promise<void>((resolve) => {
        release = resolve
      })
      return { held, release }
    })()
    const lists: string[] = []
    await open(page, baseURL!, '/query', {
      stations: async (url) => {
        const dataset = url.searchParams.get('parameters') ?? ''
        lists.push(dataset)
        // the hourly list is held until the test lets it go
        if (dataset === 'hourly/temperature_air') {
          await hourlyList.held
          return { stations: hourly }
        }
        return { stations: DAILY_STATIONS }
      },
    })
    const list = page.locator('.cm-tooltip-autocomplete')
    const HOURLY = 'wetterdienst.dwd.observation.hourly.temperature_air'
    await write(page, `SELECT * FROM ${WIDE} w JOIN ${STATIONS} s USING (station_id) WHERE s.name = 'Alb`)
    await page.keyboard.press('Control+Space')
    await expect(list).toContainText('Albstadt-Badkap')
    // the FROM is changed to the hourly dataset: its list is asked for, and while it is held no name of the daily list is offered
    await write(page, `SELECT * FROM ${HOURLY} w JOIN ${STATIONS} s USING (station_id) WHERE s.name = 'Alb`)
    await page.keyboard.press('Control+Space')
    await expect.poll(() => lists).toContain('hourly/temperature_air')
    // nothing is offered: the list is closed, not showing the daily names
    await expect(list).toHaveCount(0)
    hourlyList.release()
    await expect(list).toContainText('Albrechtsburg-Stundenmess')
    await expect(list.getByText('Albstadt-Badkap')).toHaveCount(0)
    // the lists are read once for the visit: the daily one is not asked for again when the FROM goes back
    await page.keyboard.press('Escape')
    await write(page, `SELECT * FROM ${WIDE} w JOIN ${STATIONS} s USING (station_id) WHERE s.name = 'Alb`)
    await page.keyboard.press('Control+Space')
    await expect(list).toContainText('Albstadt-Badkap')
    await expect(list.getByText('Albrechtsburg-Stundenmess')).toHaveCount(0)
    expect(lists.filter(dataset => dataset === 'daily/climate_summary')).toHaveLength(1)
    expect(lists.filter(dataset => dataset === 'hourly/temperature_air')).toHaveLength(1)
  })

  test('suggests the WMO, WIGOS and ICAO ids of the stations, with their names, and only of stations whose list fills them (GH-4711)', async ({ page, baseURL }) => {
    const withIds = DAILY_STATIONS.map(station => station.station_id === '00044'
      ? { ...station, wmo_id: '10224', wigos_id: '0-20000-0-10224', icao_id: null }
      : station.station_id === '00071' ? { ...station, wmo_id: '10838', wigos_id: null, icao_id: 'EDSA' } : station)
    await open(page, baseURL!, '/query', { stations: () => ({ stations: withIds }) })
    const list = page.locator('.cm-tooltip-autocomplete')
    await write(page, `SELECT * FROM ${STATIONS} s WHERE s.wmo_id = '`)
    await page.keyboard.press('Control+Space')
    // the ids of the stations that have one, each with the name of its station on the right; none of the others' (the ids of the stations are not)
    await expect(list.locator('li')).toHaveCount(2)
    await expect(list.locator('li', { hasText: '10224' }).locator('.cm-completionDetail')).toHaveText('Großenkneten')
    await expect(list.locator('li', { hasText: '10838' }).locator('.cm-completionDetail')).toHaveText('Albstadt-Badkap')
    await page.keyboard.press('Escape')
    await write(page, `SELECT * FROM ${STATIONS} s WHERE s.icao_id IN ('`)
    await page.keyboard.press('Control+Space')
    await expect(list.locator('li')).toHaveCount(1)
    await expect(list.locator('li').first()).toContainText('EDSA')
    await expect(list.locator('li').first().locator('.cm-completionDetail')).toHaveText('Albstadt-Badkap')
    await page.keyboard.press('Escape')
    await write(page, `SELECT * FROM ${STATIONS} WHERE wigos_id NOT LIKE '`)
    await page.keyboard.press('Control+Space')
    await expect(list.locator('li')).toHaveCount(1)
    await expect(list.locator('li').first()).toContainText('0-20000-0-10224')
  })

  test('offers the values of a station column only where a table has it, in double quotes too, and narrows a value with an apostrophe as it is typed (GH-4714)', async ({ page, baseURL }) => {
    const withApostrophe = DAILY_STATIONS.map(station => station.station_id === '00044'
      ? { ...station, name: 'Val d\'Isère', icao_id: 'ED\'DH' }
      : station)
    await open(page, baseURL!, '/query', { stations: () => ({ stations: withApostrophe }) })
    const list = page.locator('.cm-tooltip-autocomplete')
    // a values table has `station_id`, which is offered, and no `name`, which is not
    await write(page, `SELECT * FROM ${WIDE} WHERE station_id = '`)
    await page.keyboard.press('Control+Space')
    await expect(list.locator('li').first()).toBeVisible()
    await page.keyboard.press('Escape')
    await write(page, `SELECT * FROM ${WIDE} w WHERE w.name = '`)
    await page.keyboard.press('Control+Space')
    await expect(list).toHaveCount(0)
    // the column in double quotes is the column
    await write(page, `SELECT * FROM ${STATIONS} s WHERE s."icao_id" = '`)
    await page.keyboard.press('Control+Space')
    await expect(list.locator('li')).toHaveCount(1)
    // the apostrophe is written doubled, shown as it is, and what is typed of it narrows the list
    await expect(list.locator('li').first()).toContainText('ED\'DH')
    await page.keyboard.press('Escape')
    await write(page, `SELECT * FROM ${STATIONS} s WHERE s.name = 'Val d`)
    await page.keyboard.press('Control+Space')
    await expect(list.locator('li')).toHaveCount(1)
    await page.keyboard.type('\'\'Is')
    await expect(list.locator('li')).toHaveCount(1)
    await expect(list.locator('li').first()).toContainText('Val d\'Isère')
  })

  test('does not ask again for a station list that failed on every keystroke, but at once when Ctrl+Space asks (GH-4703)', async ({ page, baseURL }) => {
    let lists = 0
    await open(page, baseURL!, '/query', {
      stations: () => {
        lists++
        return new ApiFailure(500, 'the source is down')
      },
    })
    await write(page, `SELECT * FROM ${STATIONS} s WHERE s.name = '`)
    await page.keyboard.press('Control+Space')
    await expect.poll(() => lists).toBe(1)
    // each character typed asks the suggestions again, which leaves the failed list alone
    await page.keyboard.press('Escape')
    // (a keystroke at a time, as a reader types: the editor asks again after each pause, which is the case where a failing list was fetched again)
    await page.keyboard.type('Ham', { delay: 250 })
    await expect(page.locator('.cm-content')).toContainText('s.name = \'Ham')
    expect(lists).toBe(1)
    // the reader asking is another matter: one request more, though the typing asked for none
    await page.keyboard.press('Control+Space')
    await expect.poll(() => lists).toBe(2)
  })

  test('has a table browser that opens a network, filters, and puts a name into the query', async ({ page, baseURL }) => {
    await open(page, baseURL!)
    const tree = page.getByTestId('query-tree')
    await tree.getByRole('button', { name: /^dwd/ }).click()
    await tree.getByRole('button', { name: /^observation/ }).click()
    await expect(tree.getByRole('button', { name: 'daily.climate_summary', exact: true })).toBeVisible()
    await page.getByTestId('query-filter').fill('precipitation')
    await expect(tree.getByRole('button', { name: 'daily.climate_summary', exact: true })).toBeVisible()
    await expect(tree.getByRole('button', { name: 'hourly.temperature_air', exact: true })).toHaveCount(0)
    await write(page, 'SELECT * FROM ')
    await page.locator('.cm-content').press('End')
    await tree.getByRole('button', { name: 'daily.climate_summary', exact: true }).click()
    await expect(page.locator('.cm-content')).toContainText(`SELECT * FROM ${WIDE}`)
  })

  test('shows the result as a chart and as the statistics of its columns, and back as a table', async ({ page, baseURL }) => {
    const seen = await open(page, baseURL!)
    await run(page, SERIES)
    await expect(page.getByTestId('query-count')).toHaveText('Rows: 6')
    await expect(page.getByTestId('query-view-table')).toHaveAttribute('aria-selected', 'true')
    const before = seen.values.length
    // a line for each station, drawn as SVG by ECharts, with nothing asked of the server
    await page.getByTestId('query-view-chart').click()
    const stage = page.getByTestId('query-chart-stage')
    await expect(stage).toHaveAttribute('data-drawn', 'true')
    await expect(stage).toHaveAttribute('data-chart-kind', 'line')
    await expect(stage.locator('svg')).toBeVisible()
    // the two lines, one for each station: paths of the series' colours, as wide as the plot
    const widths = await stage.locator('svg path[stroke="#3b82f6"], svg path[stroke="#16a34a"]').evaluateAll(paths => paths.map(path => (path as SVGPathElement).getBoundingClientRect().width))
    expect(widths.filter(width => width > 100)).toHaveLength(2)
    await expect(stage).toContainText('temperature_air_mean_2m (°C)')
    await expect(page.getByTestId('query-result')).toBeHidden()
    expect(seen.values).toHaveLength(before)
    // the statistics of the columns: DuckDB's SUMMARIZE of the result
    await page.getByTestId('query-view-columns').click()
    await expect(page.getByTestId('query-column-card')).toHaveCount(3)
    await expect(page.getByTestId('query-columns')).toContainText('temperature_air_mean_2m')
    await expect(page.getByTestId('query-columns')).toContainText('DOUBLE')
    await expect(page.getByTestId('query-columns')).toContainText('Standard deviation')
    await page.getByTestId('query-view-table').click()
    await expect(page.getByTestId('query-result')).toBeVisible()
    expect(seen.policy).toEqual([])
    expect(seen.foreign).toEqual([])
  })

  test('picks the type, the x and y columns and the split of the chart, and takes the automatic choice back', async ({ page, baseURL }) => {
    const seen = await open(page, baseURL!)
    await run(page, SERIES)
    await page.getByTestId('query-view-chart').click()
    const stage = page.getByTestId('query-chart-stage')
    await expect(stage).toHaveAttribute('data-chart-kind', 'line')
    const choose = async (picker: string, option: string) => {
      await page.getByTestId(picker).click()
      await page.getByRole('option', { name: option, exact: true }).click()
    }
    // the pickers start on the automatic choice
    await expect(page.getByTestId('query-chart-type')).toContainText('Lines')
    await expect(page.getByTestId('query-chart-x')).toContainText('timestamp')
    await expect(page.getByTestId('query-chart-y')).toContainText('temperature_air_mean_2m')
    await expect(page.getByTestId('query-chart-split')).toContainText('All text columns (default)')
    await expect(page.getByTestId('query-chart-reset')).toHaveCount(0)
    // split by none: one line (the legend names two, split by the station)
    await expect(stage).toContainText('00011')
    await choose('query-chart-split', 'None')
    await expect(stage).not.toContainText('00011')
    await expect(page.getByTestId('query-chart-reset')).toBeVisible()
    // the type: bars, and points, which a time cannot be the x axis of
    await choose('query-chart-type', 'Bars')
    await expect(stage).toHaveAttribute('data-chart-kind', 'bar')
    await choose('query-chart-type', 'Points')
    await expect(page.getByTestId('query-chart-none')).toContainText('Points need a number on the x axis')
    // the x axis: the number, against which there is nothing else to draw until the y axis has another
    await choose('query-chart-type', 'Lines')
    await choose('query-chart-x', 'station_id')
    await expect(page.getByTestId('query-chart-none')).toContainText('Lines need a time, a date or a number on the x axis')
    await choose('query-chart-type', 'Bars')
    await expect(stage).toHaveAttribute('data-chart-kind', 'bar')
    await expect(stage).toContainText('station_id')
    // the y axis: its menu offers the number columns but the x axis's
    await page.getByTestId('query-chart-y').click()
    await expect(page.getByRole('option', { name: 'temperature_air_mean_2m' })).toBeVisible()
    await page.keyboard.press('Escape')
    // back to the automatic choice, and kept where the columns are the same, taken away where a query has other ones
    await page.getByTestId('query-chart-reset').click()
    await expect(stage).toHaveAttribute('data-chart-kind', 'line')
    await expect(page.getByTestId('query-chart-reset')).toHaveCount(0)
    await choose('query-chart-type', 'Bars')
    await run(page, SERIES)
    await expect(page.getByTestId('query-chart-type')).toContainText('Bars')
    await run(page, MEAN)
    await expect(page.getByTestId('query-chart-reset')).toHaveCount(0)
    await expect(page.getByTestId('query-chart-x')).toContainText('name')
    // the picks asked the server for nothing
    expect(seen.values).toHaveLength(3)
    expect(seen.foreign).toEqual([])
  })

  test('says the statistics of the columns with no thousands separator in an integer column, and counts the different values', async ({ page, baseURL }) => {
    await open(page, baseURL!)
    await run(page, `SELECT 2019 AS year, i % 3 AS rest FROM range(6) t(i) UNION ALL SELECT 2020, 7`)
    await page.getByTestId('query-view-columns').click()
    const cards = page.getByTestId('query-column-card')
    await expect(cards).toHaveCount(2)
    await expect(cards.first()).toContainText('2019')
    await expect(cards.first()).toContainText('2019.143')
    await expect(cards.first()).not.toContainText('2,019')
    await expect(cards.nth(1)).toContainText('Different values')
    await expect(cards.nth(1)).not.toContainText('≈')
  })

  test('says why a result has no chart', async ({ page, baseURL }) => {
    await open(page, baseURL!)
    await run(page, `SELECT station_id, name FROM ${STATIONS} WHERE region = 'Bayern'`)
    await page.getByTestId('query-view-chart').click()
    await expect(page.getByTestId('query-chart-none')).toContainText('has no column of numbers')
  })
})

test.describe('the query page on a phone', () => {
  test.describe.configure({ timeout: 120_000 })
  test.use({ viewport: { width: 390, height: 844 } })

  test('keeps the tables behind a button, does not scroll sideways, and runs the query', async ({ page, baseURL }) => {
    await open(page, baseURL!)
    await expect(page.getByTestId('query-tree')).toHaveCount(0)
    await page.getByTestId('query-tables-toggle').click()
    await expect(page.getByTestId('query-tree')).toBeVisible()
    await page.getByTestId('query-tables-toggle').click()
    await write(page, MEAN)
    await page.getByTestId('query-run').click()
    await expect(page.getByTestId('query-count')).toHaveText('Rows: 2', { timeout: 60_000 })
    const sideways = () => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
    expect(await sideways()).toBeLessThanOrEqual(0)
    // nor does the chart or the statistics of the columns
    await page.getByTestId('query-view-chart').click()
    await expect(page.getByTestId('query-chart-stage')).toHaveAttribute('data-drawn', 'true')
    expect(await sideways()).toBeLessThanOrEqual(0)
    // the pickers of the chart, one under the other, and with a menu open
    await page.getByTestId('query-chart-type').click()
    await expect(page.getByRole('option', { name: 'Bars' })).toBeVisible()
    expect(await sideways()).toBeLessThanOrEqual(0)
    await page.getByRole('option', { name: 'Bars' }).click()
    await page.getByTestId('query-chart-y').click()
    expect(await sideways()).toBeLessThanOrEqual(0)
    await page.keyboard.press('Escape')
    expect(await sideways()).toBeLessThanOrEqual(0)
    await page.getByTestId('query-view-columns').click()
    await expect(page.getByTestId('query-column-card')).toHaveCount(2)
    expect(await sideways()).toBeLessThanOrEqual(0)
  })
})

test.describe('the navigation', () => {
  test('lists the query among the tools and opens it from the home page', async ({ page, baseURL }) => {
    await page.context().addCookies([{ name: 'wd_lang_pick', value: 'en', url: baseURL! }])
    await mockBackend(page, baseURL!)
    await page.goto('/')
    await page.getByRole('main').getByRole('link', { name: new RegExp(en.queryPage.title) }).first().click()
    await expect(page).toHaveURL(/\/query$/)
    await expect(page.getByRole('heading', { level: 1, name: en.queryPage.title })).toBeVisible()
  })
})
