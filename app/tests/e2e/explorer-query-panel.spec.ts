import type { Page } from '@playwright/test'
import { expect, test } from '@playwright/test'
import { mockBackend } from './accessibility/mock-backend'
import { gotoWaitsForHydration } from './hydration'

// The Explorer's SQL panel (GH-4560), in a browser with DuckDB-wasm itself, as the Query page's spec has it: the database is shut before the
// first query (no extension, no file or address, the settings locked), the rows are loaded as one Arrow table, and a function that lives in
// an extension says that none is loaded. The API is answered by the mock backend, so the spec needs nothing but the app.

// the server's page is on the screen before the script has taken it over (GH-4668): `goto` returns when it has
gotoWaitsForHydration(test)

const PATH = '/explorer?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&parameters=temperature_air_max_2m,temperature_air_mean_2m&mode=station&stations=00011'

/** What the page reached for besides the app */
interface Seen {
  /** Every request to a host that is not the app's */
  foreign: string[]
  /** The messages of the console that name the extensions' host or a Content-Security-Policy */
  policy: string[]
}

/** The files of the engine, as the address of a request or a link names them */
const ENGINE = /duckdb-(?:eh|browser-eh)/

async function openPanel(page: Page, baseURL: string, asked: string[] = []): Promise<Seen> {
  const seen: Seen = { foreign: [], policy: [] }
  const origin = new URL(baseURL).origin
  page.on('request', (request) => {
    if (ENGINE.test(request.url()))
      asked.push(request.url())
    if (!request.url().startsWith(origin) && !/^(?:data|blob):/.test(request.url()))
      seen.foreign.push(request.url())
  })
  page.on('console', (message) => {
    if (/extensions\.duckdb\.org|content security policy/i.test(message.text()))
      seen.policy.push(message.text())
  })
  // Show scrolls smoothly to its answer unless less motion is asked for, and a press on what is in the result can be lost during the scroll (GH-5306)
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await mockBackend(page, baseURL, {})
  await page.goto(PATH)
  await page.getByRole('button', { name: 'Show', exact: true }).click()
  await expect(page.getByRole('table').first()).toBeVisible()
  await page.getByRole('button', { name: 'Transform with SQL Query' }).click()
  return seen
}

test.describe('the explorer\'s query panel', () => {
  // DuckDB-wasm is started in the page
  test.describe.configure({ timeout: 120_000 })
  test.use({ viewport: { width: 1280, height: 900 } })

  test('runs a query on the rows with DuckDB shut, and reaches nothing but the app', async ({ page, baseURL }) => {
    const seen = await openPanel(page, baseURL!)
    await page.getByRole('button', { name: 'Run Query' }).click()
    await expect(page.getByText(/Query executed successfully: \d+ row\(s\) returned/)).toBeVisible({ timeout: 60_000 })
    // a query on the table the rows were loaded into, with a function of the core
    await page.locator('textarea').fill('SELECT parameter, count(*) AS n, round(avg(value), 1) AS mean FROM data GROUP BY parameter ORDER BY parameter')
    await page.getByRole('button', { name: 'Run Query' }).click()
    await expect(page.getByText('Query executed successfully: 2 row(s) returned')).toBeVisible({ timeout: 60_000 })
    expect(seen.foreign).toEqual([])
    expect(seen.policy).toEqual([])
  })

  // The engine is some 5 MB (GH-4869). A production build alone names files ahead of their use, so it is CI's run of this that holds the HTML
  test('fetches the engine for the first query, and no page names it ahead of that', async ({ page, baseURL, request }) => {
    for (const path of ['/', PATH, '/query', '/history', '/map', '/meteogram', '/radar', '/stripes', '/compare', '/kostra', '/docs']) {
      const answer = await request.get(path)
      expect(answer.ok(), path).toBe(true)
      expect(await answer.text(), path).not.toMatch(ENGINE)
    }

    const asked: string[] = []
    await openPanel(page, baseURL!, asked)
    await page.waitForLoadState('networkidle')
    expect(asked).toEqual([])
    await page.getByRole('button', { name: 'Run Query' }).click()
    await expect(page.getByText(/Query executed successfully/)).toBeVisible({ timeout: 60_000 })
    expect(asked.length).toBeGreaterThan(0)
  })

  // a start of the engine that cannot load its files answers nothing: the panel reads them first, and says what failed
  test('says that the engine could not be loaded, and loads it at the next run', async ({ page, baseURL }) => {
    await openPanel(page, baseURL!)
    await page.route(/duckdb-eh[^/]*\.wasm/, route => route.abort())
    await page.getByRole('button', { name: 'Run Query' }).click()
    await expect(page.getByText(/Failed to initialize database/)).toBeVisible({ timeout: 60_000 })
    await page.unroute(/duckdb-eh[^/]*\.wasm/)
    await page.getByRole('button', { name: 'Run Query' }).click()
    await expect(page.getByText(/Query executed successfully/)).toBeVisible({ timeout: 60_000 })
  })

  test('says that no extension is loaded for a function that lives in one, and fetches none', async ({ page, baseURL }) => {
    const seen = await openPanel(page, baseURL!)
    await page.locator('textarea').fill('SELECT json_extract(\'{}\', \'$.a\')')
    // the syntax check, which DuckDB answers with its own words, and the note after them
    await expect(page.getByText('Syntax Error')).toBeVisible({ timeout: 60_000 })
    await expect(page.getByText(/exists in the json extension/)).toBeVisible()
    await expect(page.getByTestId('query-syntax-note')).toHaveText(/^This page loads no DuckDB extensions/)
    await expect(page.getByRole('button', { name: 'Run Query' })).toBeDisabled()
    expect(seen.foreign).toEqual([])
    expect(seen.policy).toEqual([])
  })
})
