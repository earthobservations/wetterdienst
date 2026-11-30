import type { Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'
import { defaultHandlers, mockBackend } from './accessibility/mock-backend'

// The Query page (GH-4554), by its main path in a browser, with DuckDB-wasm itself: a query is written, the plan names the one request
// it will make, the values come, the query runs on them in the browser and the result is exported. The REST API is the accessibility
// spec's mock (answered in the browser, so nothing here reaches a provider) with a `values` of a few known rows, and the page is held
// to what it promises: the server is asked for the requests of the plan and nothing else, and no request leaves the page for any other
// host (DuckDB-wasm fetches the extensions it lacks from extensions.duckdb.org, and the page loads none).

const en = JSON.parse(readFileSync(fileURLToPath(new URL('../../i18n/locales/en.json', import.meta.url)), 'utf-8'))

const MEAN = `SELECT s.name, round(avg(v.value), 1) AS mean
FROM dwd.observation."daily/climate_summary" v
JOIN dwd.observation.stations s USING (station_id)
WHERE s.name IN ('Donaueschingen (Landeplatz)', 'Großenkneten')
  AND v.timestamp BETWEEN '2026-09-01' AND '2026-09-30'
  AND v.parameter = 'temperature_air_mean_2m'
GROUP BY ALL
ORDER BY s.name`

interface Seen {
  /** The requests of `GET /api/values` the page made, by their query */
  values: Record<string, string>[]
  /** Every request the page made to a host that is not the app's */
  foreign: string[]
  /** The messages of the console that name the extensions' host or a Content-Security-Policy */
  policy: string[]
}

async function open(page: Page, baseURL: string, path = '/query'): Promise<Seen> {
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
  await page.context().addCookies([{ name: 'wd_lang', value: 'en', url: baseURL }])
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
    await expect(page.getByTestId('query-plan-values')).toContainText('v.timestamp 2026-09-01')
    await expect(page.getByTestId('query-plan-values')).toContainText('v.parameter = \'temperature_air_mean_2m\'')
    const rows = await page.getByTestId('query-result').locator('tbody tr').evaluateAll(trs => trs.map(tr => [...tr.querySelectorAll('td')].map(td => td.textContent?.trim())))
    expect(rows).toEqual([['Donaueschingen (Landeplatz)', '11'], ['Großenkneten', '22']])
    // whose data it is, and what was done to it
    await expect(page.getByTestId('query-credit')).toContainText('Source: Deutscher Wetterdienst')
    await expect(page.getByTestId('query-credit')).toContainText('Creative Commons Attribution 4.0 International')
  })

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
    await expect(page.getByTestId('query-request-rows')).toContainText('Rows: up to about')
    expect(seen.values).toEqual([])
    await expect(page.getByTestId('query-result')).toHaveCount(0)
  })

  test('refuses a query with no window or no stations with the way to write one, and asks for no values', async ({ page, baseURL }) => {
    const seen = await open(page, baseURL!)
    await run(page, `SELECT * FROM dwd.observation."daily/climate_summary" WHERE station_id = '00011'`)
    await expect(page.getByTestId('query-failure')).toContainText('has no time window')
    await expect(page.getByTestId('query-failure')).toContainText('timestamp BETWEEN')
    await run(page, `SELECT * FROM dwd.observation."daily/climate_summary" WHERE timestamp BETWEEN '2026-09-01' AND '2026-09-30'`)
    await expect(page.getByTestId('query-failure')).toContainText('has no condition that names stations')
    expect(seen.values).toEqual([])
  })

  test('runs a station list query with no values asked for, and a condition the browser applies says so', async ({ page, baseURL }) => {
    const seen = await open(page, baseURL!)
    await run(page, `SELECT name, elevation FROM dwd.observation.stations WHERE region = 'Bayern' ORDER BY name`)
    await expect(page.getByTestId('query-count')).toHaveText('Rows: 2')
    await expect(page.getByTestId('query-plan-values')).toContainText('No values are asked for')
    await expect(page.getByTestId('query-plan-here')).toContainText('stations.region')
    expect(seen.values).toEqual([])
  })

  test('tells DuckDB\'s error for a query it cannot read, before anything is asked of the server', async ({ page, baseURL }) => {
    const seen = await open(page, baseURL!)
    await run(page, `SELECT nope FROM dwd.observation.stations`)
    await expect(page.getByTestId('query-failure')).toContainText('DuckDB cannot read this query')
    await expect(page.getByTestId('query-failure')).toContainText('nope')
    expect(seen.values).toEqual([])
  })

  test('loads no extension and reaches no file or address: no request leaves the page, and Parquet and a remote file are refused', async ({ page, baseURL }) => {
    const seen = await open(page, baseURL!)
    await run(page, `SELECT * FROM read_parquet('x.parquet')`)
    await expect(page.getByTestId('query-failure')).toContainText('parquet extension')
    await expect(page.getByTestId('query-failure')).toContainText('This page loads no DuckDB extensions')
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

  test('suggests the tables, the parameters with their units, the columns and the names of the stations', async ({ page, baseURL }) => {
    await open(page, baseURL!)
    const list = page.locator('.cm-tooltip-autocomplete')
    await write(page, 'SELECT * FROM dwd.observation.')
    await page.keyboard.press('Control+Space')
    await expect(list).toContainText('"daily/climate_summary"')
    await expect(list).toContainText('stations')
    await write(page, `SELECT * FROM dwd.observation."daily/climate_summary" WHERE parameter = 'temperature_air_m`)
    await page.keyboard.press('Control+Space')
    await expect(list.locator('li').first()).toContainText('temperature_air_max_2m')
    await expect(list.locator('.cm-completionDetail').first()).toHaveText('°C')
    // the words of the glossary, beside the list
    await expect(page.locator('.cm-completionInfo')).toContainText('Maximum air temperature at 2 m height.')
    await write(page, `SELECT * FROM dwd.observation.stations s WHERE s.name = 'Gro`)
    await page.keyboard.press('Control+Space')
    await expect(list).toContainText('Großenkneten')
    await write(page, `SELECT v. FROM dwd.observation."daily/climate_summary" v`)
    await page.keyboard.press('ControlOrMeta+Home')
    for (let step = 0; step < 'SELECT v.'.length; step++)
      await page.keyboard.press('ArrowRight')
    await page.keyboard.press('Control+Space')
    await expect(list).toContainText('quality_flags')
    await page.keyboard.press('Escape')
    await expect(list).toHaveCount(0)
  })

  test('has a table browser that opens a network, filters, and puts a name into the query', async ({ page, baseURL }) => {
    await open(page, baseURL!)
    const tree = page.getByTestId('query-tree')
    await tree.getByRole('button', { name: /^dwd/ }).click()
    await tree.getByRole('button', { name: /^observation/ }).click()
    await expect(tree.getByRole('button', { name: '"daily/climate_summary"', exact: true })).toBeVisible()
    await page.getByTestId('query-filter').fill('precipitation')
    await expect(tree.getByRole('button', { name: '"daily/climate_summary"', exact: true })).toBeVisible()
    await expect(tree.getByRole('button', { name: '"hourly/temperature_air"', exact: true })).toHaveCount(0)
    await write(page, 'SELECT * FROM ')
    await page.locator('.cm-content').press('End')
    await tree.getByRole('button', { name: '"daily/climate_summary"', exact: true }).click()
    await expect(page.locator('.cm-content')).toContainText('SELECT * FROM dwd.observation."daily/climate_summary"')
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
    const sideways = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
    expect(sideways).toBeLessThanOrEqual(0)
  })
})

test.describe('the navigation', () => {
  test('lists the query among the tools and opens it from the home page', async ({ page, baseURL }) => {
    await page.context().addCookies([{ name: 'wd_lang', value: 'en', url: baseURL! }])
    await mockBackend(page, baseURL!)
    await page.goto('/')
    await page.getByRole('main').getByRole('link', { name: new RegExp(en.queryPage.title) }).first().click()
    await expect(page).toHaveURL(/\/query$/)
    await expect(page.getByRole('heading', { level: 1, name: en.queryPage.title })).toBeVisible()
  })
})
