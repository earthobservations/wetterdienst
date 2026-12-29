import type { Locator, Page } from '@playwright/test'
import { mkdirSync } from 'node:fs'
import process from 'node:process'
import { expect, test } from '@playwright/test'
import { defaultHandlers, mockBackend } from './accessibility/mock-backend'
import { gotoWaitsForHydration } from './hydration'

// The Query page's editor and chart (GH-4664), in a browser with DuckDB-wasm itself and the REST API mocked in the page, as `query.spec.ts`
// has them: Tab accepts a suggestion or indents and Escape then Tab leaves the editor; a result of 20,431 days is drawn whole, its one
// 312 mm day among them, as bars where it is a rainfall (the coverage says `sum`) and as lines where it is not; a hover tells the values.
// With `QUERY_SHOTS=<directory>` the specs also write screenshots there (a way to look at the change, not an assertion).

// the server's page is on the screen before the script has taken it over (GH-4668): `goto` returns when it has
gotoWaitsForHydration(test)

const WIDE = 'wetterdienst.dwd.observation.daily.climate_summary'
const DAY = 86_400_000
const FIRST = Date.UTC(1971, 0, 1)
const LAST = Date.UTC(2026, 11, 8)
const FLOOD = Date.UTC(2002, 7, 12)
const SHOTS = process.env.QUERY_SHOTS

/** A daily series of a station, the rain a few millimetres on some days and 312 mm on the one of the flood, the temperature a year's wave */
function days(parameter: string, from: number, to: number) {
  const rows = []
  for (let at = Math.max(from, FIRST); at <= Math.min(to, LAST); at += DAY) {
    const index = Math.round((at - FIRST) / DAY)
    const value = parameter.includes('precipitation')
      ? at === FLOOD ? 312 : (index * 7919) % 17 < 6 ? Math.round(((index * 104729) % 120)) / 10 : 0
      : Math.round((9 + 9 * Math.sin((at / DAY / 365.25) * 2 * Math.PI - 1.9) + (((index * 7919) % 70) - 35) / 10 + (parameter.includes('max') ? 5 : parameter.includes('min') ? -5 : 0)) * 10) / 10
    rows.push({ station_id: '00011', resolution: 'daily', dataset: 'climate_summary', parameter, timestamp: new Date(at).toISOString().replace('Z', '000+00:00'), value, quality_flags: null })
  }
  return rows
}

/** The messages of the console that name a Content-Security-Policy (the chart's canvas and tooltip may break none: no `eval`, no inline script) */
const policy = new WeakMap<Page, string[]>()

async function open(page: Page, baseURL: string, scheme: 'light' | 'dark' = 'light') {
  const found: string[] = []
  policy.set(page, found)
  page.on('console', message => /content security policy/i.test(message.text()) && found.push(message.text()))
  const defaults = defaultHandlers()
  if (scheme === 'dark')
    await page.context().addInitScript(() => localStorage.setItem('nuxt-color-mode', 'dark'))
  await page.context().addCookies([{ name: 'wd_lang_pick', value: 'en', url: baseURL }])
  await mockBackend(page, baseURL, {
    values: (url) => {
      const [from, to] = (url.searchParams.get('timestamp') ?? '').split('/').map(part => Date.parse(part))
      // `daily/climate_summary/a,daily/climate_summary/b` (or the dataset alone: both of the two the spec reads)
      const names = (url.searchParams.get('parameters') ?? '').split(',').map(part => part.split('/')[2]).filter((name): name is string => !!name)
      const asked = names.length ? names : ['temperature_air_mean_2m', 'precipitation_height']
      return {
        metadata: { provider: { name_local: 'Deutscher Wetterdienst', license: { spdx_id: 'CC-BY-4.0', name: 'Creative Commons Attribution 4.0 International', url: 'https://creativecommons.org/licenses/by/4.0/' }, attribution: 'Source: Deutscher Wetterdienst' }, warnings: [] },
        values: asked.flatMap(parameter => days(parameter, from!, to!)),
      }
    },
    version: defaults.version!,
  })
  await page.goto('/query')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Query')
}

async function write(page: Page, sql: string) {
  await page.locator('.cm-content').click()
  await page.keyboard.press('ControlOrMeta+a')
  await page.keyboard.insertText(sql)
}

const sqlOf = (columns: string[]) => `SELECT w.timestamp, ${columns.map(column => `w.${column}`).join(', ')} FROM ${WIDE} w WHERE w.station_id = '00011' AND w.timestamp BETWEEN '1971-01-01' AND '2026-12-08' ORDER BY 1`

async function chartOf(page: Page, column: string | string[]) {
  await write(page, sqlOf([column].flat()))
  await page.getByTestId('query-run').click()
  await expect(page.getByTestId('query-count')).toHaveText('Rows: 20431', { timeout: 90_000 })
  await page.getByTestId('query-view-chart').click()
  const stage = page.getByTestId('query-chart-stage')
  await expect(stage).toHaveAttribute('data-drawn', 'true', { timeout: 60_000 })
  // all the rows are in the chart, not the table's first ones: the note of a cut that is waiting for them is gone
  await expect(page.getByTestId('query-chart-notes')).not.toContainText('rows.')
  return stage
}

/** The tallest bar of the chart (SVG, the first series' colour): where it is and how tall */
async function tallestBar(stage: Locator) {
  return stage.locator('svg path[fill="#3b82f6"]').evaluateAll((paths) => {
    let best = { height: 0, x: 0, y: 0 }
    for (const path of paths) {
      const box = (path as SVGPathElement).getBoundingClientRect()
      if (box.height > best.height)
        best = { height: box.height, x: box.x + box.width / 2, y: box.y + box.height / 2 }
    }
    return best
  })
}

/** A screenshot of the viewport with `target` brought to its middle (only where QUERY_SHOTS is set) */
async function shot(page: Page, name: string, target: Locator) {
  mkdirSync(SHOTS!, { recursive: true })
  await target.evaluate(element => element.scrollIntoView({ block: 'center' }))
  await page.screenshot({ path: `${SHOTS}/${name}.png`, fullPage: false })
}

test.describe('the editor of the query page: Tab', () => {
  test.use({ viewport: { width: 1280, height: 900 } })
  test.describe.configure({ timeout: 120_000 })

  const focusIsInEditor = (page: Page) => page.evaluate(() => !!document.activeElement?.closest('.cm-editor'))

  test('accepts an open suggestion, indents and outdents otherwise, and Escape then Tab leaves the editor', async ({ page, baseURL }) => {
    await open(page, baseURL!)
    const list = page.locator('.cm-tooltip-autocomplete')
    // an open suggestion: Tab takes the first one, and does not indent or leave
    await write(page, 'SELECT * FROM wetterdienst.dwd.observation.')
    await page.keyboard.press('Control+Space')
    await expect(list).toContainText('daily')
    // CodeMirror takes no key for a list that opened under 75 ms ago (`interactionDelay`, against accepting by accident): Tab would indent
    await page.waitForTimeout(100)
    await page.keyboard.press('Tab')
    await expect(list).toHaveCount(0)
    await expect(page.locator('.cm-content')).toContainText('wetterdienst.dwd.observation.stations')
    expect(await focusIsInEditor(page)).toBe(true)
    // none open: Tab indents the line and Shift+Tab takes it back
    await write(page, 'SELECT 1')
    await page.keyboard.press('Tab')
    await expect(page.locator('.cm-line').first()).toHaveText(/^\s{2}SELECT 1$/)
    expect(await focusIsInEditor(page)).toBe(true)
    await page.keyboard.press('Shift+Tab')
    await expect(page.locator('.cm-line').first()).toHaveText('SELECT 1')
    expect(await focusIsInEditor(page)).toBe(true)
    // Escape closes an open suggestion and nothing more: the next Tab is the editor's
    await write(page, 'SELECT * FROM wetterdienst.dwd.observation.')
    await page.keyboard.press('Control+Space')
    await expect(list).toContainText('daily')
    await page.keyboard.press('Escape')
    await expect(list).toHaveCount(0)
    await page.keyboard.press('Tab')
    expect(await focusIsInEditor(page)).toBe(true)
    // a second Escape, then Tab, goes on to the next control: the keyboard is never trapped (WCAG 2.1.2)
    await page.keyboard.press('Escape')
    await page.keyboard.press('Tab')
    expect(await focusIsInEditor(page)).toBe(false)
    // and Shift+Tab comes back into it
    await page.keyboard.press('Shift+Tab')
    expect(await focusIsInEditor(page)).toBe(true)
  })

  test('Escape with a selection collapses it and still arms the way out: Escape, then Tab, leaves the editor', async ({ page, baseURL }) => {
    await open(page, baseURL!)
    await write(page, 'SELECT 1')
    await page.keyboard.press('ControlOrMeta+a')
    await page.keyboard.press('Escape')
    // the selection is collapsed, and nothing was typed over it
    await expect(page.locator('.cm-line').first()).toHaveText('SELECT 1')
    await page.keyboard.press('Tab')
    expect(await focusIsInEditor(page)).toBe(false)
  })

  test('tells the keys under the field', async ({ page, baseURL }) => {
    await open(page, baseURL!)
    await expect(page.getByText('Tab accepts a suggestion or indents; to leave the editor, press Escape, then Tab.')).toBeVisible()
  })
})

test.describe('the chart of the query page draws every row', () => {
  test.use({ viewport: { width: 1280, height: 900 } })
  test.describe.configure({ timeout: 180_000 })

  test('a rainfall of 20,431 days is bars with its 312 mm, which a hover tells with its unit; a temperature is lines', async ({ page, baseURL }) => {
    await open(page, baseURL!)
    const stage = await chartOf(page, 'precipitation_height')
    // the automatic choice for a sum: bars, thinned to the width (more days than pixels), and said so
    await expect(stage).toHaveAttribute('data-chart-kind', 'bar')
    await expect(stage).toHaveAttribute('data-chart-thinned', 'true')
    await expect(page.getByTestId('query-chart-type')).toContainText('Bars')
    await expect(page.getByTestId('query-chart-reset')).toHaveCount(0)
    await expect(page.getByTestId('query-chart-notes')).toContainText('each pixel column shows its extreme values')
    // bars on a time axis, to scale: the days are where they are, and the axis has year ticks as a line chart's has
    await expect(stage).toContainText('1980')
    await expect(stage).not.toContainText('1971-01-05')
    // the 312 mm: the tallest bar of the plot, hovered, tells the day and the value
    const tallest = await tallestBar(stage)
    expect(tallest.height).toBeGreaterThan(100)
    await page.mouse.move(tallest.x, tallest.y)
    const tip = stage.locator('.qc-tip')
    await expect(tip).toContainText('12 Aug 2002')
    await expect(tip).toContainText('312 mm')
    await expect(tip).toContainText('precipitation_height')
    // Escape closes the tooltip
    await page.keyboard.press('Escape')
    await expect(tip).toBeHidden()
    expect(policy.get(page)).toEqual([])
    await page.mouse.move(tallest.x, tallest.y + 1)
    await page.mouse.move(tallest.x + 1, tallest.y)
    // the reader's own choice wins, and the button takes the automatic one back
    await page.getByTestId('query-chart-type').click()
    await page.getByRole('option', { name: 'Lines', exact: true }).click()
    await expect(stage).toHaveAttribute('data-chart-kind', 'line')
    await expect(page.getByTestId('query-chart-reset')).toBeVisible()
    await page.getByTestId('query-chart-reset').click()
    await expect(stage).toHaveAttribute('data-chart-kind', 'bar')

    // a temperature is drawn as lines
    const lines = await chartOf(page, 'temperature_air_mean_2m')
    await expect(lines).toHaveAttribute('data-chart-kind', 'line')
    await expect(lines).toHaveAttribute('data-chart-thinned', 'true')
    // the highest and the lowest temperature of 20,431 days: two lines that keep the same x, so a hover anywhere shows both
    const two = await chartOf(page, ['temperature_air_max_2m', 'temperature_air_min_2m'])
    await expect(two).toHaveAttribute('data-chart-kind', 'line')
    await expect(two).toHaveAttribute('data-chart-thinned', 'true')
    const box = (await two.boundingBox())!
    for (const share of [0.2, 0.37, 0.61, 0.83]) {
      await page.mouse.move(box.x + box.width * share, box.y + box.height / 2)
      const tip = two.locator('.qc-tip')
      await expect(tip).toContainText('temperature_air_max_2m')
      await expect(tip).toContainText('temperature_air_min_2m')
      expect(await tip.locator('.qc-tip-row').count()).toBe(2)
    }
  })

  test('a result of more points than a few thousand is drawn on canvas, with every point', async ({ page, baseURL }) => {
    await open(page, baseURL!)
    await write(page, `SELECT w.temperature_air_mean_2m, w.precipitation_height FROM ${WIDE} w WHERE w.station_id = '00011' AND w.timestamp BETWEEN '1971-01-01' AND '2026-12-08'`)
    await page.getByTestId('query-run').click()
    await expect(page.getByTestId('query-count')).toHaveText('Rows: 20431', { timeout: 90_000 })
    await page.getByTestId('query-view-chart').click()
    const stage = page.getByTestId('query-chart-stage')
    await expect(stage).toHaveAttribute('data-drawn', 'true', { timeout: 60_000 })
    await expect(stage).toHaveAttribute('data-chart-kind', 'scatter')
    await expect(stage).toHaveAttribute('data-chart-renderer', 'canvas')
    await expect(stage.locator('canvas').first()).toBeVisible()
    await expect(stage.locator('svg')).toHaveCount(0)
    // the points are hovered too, and the page's policy (no eval, no inline script) is broken by none of it
    await stage.hover()
    expect(policy.get(page)).toEqual([])
  })
})

test.describe('the chart of the query page on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 } })
  test.describe.configure({ timeout: 180_000 })

  test('draws the same, in the width of the phone', async ({ page, baseURL }) => {
    await open(page, baseURL!)
    const stage = await chartOf(page, 'precipitation_height')
    await expect(stage).toHaveAttribute('data-chart-kind', 'bar')
    const box = await stage.boundingBox()
    expect(box!.width).toBeLessThanOrEqual(390)
  })
})

// Screenshots of the change in the light and the dark scheme, on a wide screen and a phone: where QUERY_SHOTS names a directory
test.describe('screenshots of the editor and the chart', () => {
  test.skip(!SHOTS, 'QUERY_SHOTS names the directory the screenshots are written to')
  test.describe.configure({ timeout: 240_000 })

  for (const scheme of ['light', 'dark'] as const) {
    for (const [size, viewport] of [['desktop', { width: 1280, height: 900 }], ['phone', { width: 390, height: 844 }]] as const) {
      test(`${scheme} ${size}`, async ({ browser, baseURL }) => {
        const context = await browser.newContext({ viewport, colorScheme: scheme, deviceScaleFactor: 1 })
        const page = await context.newPage()
        await open(page, baseURL!, scheme)
        // the editor with an open suggestion, and the hint under the field
        await write(page, 'SELECT * FROM wetterdienst.dwd.observation.')
        await page.keyboard.press('Control+Space')
        await expect(page.locator('.cm-tooltip-autocomplete')).toContainText('daily')
        await shot(page, `editor-completion-${scheme}-${size}`, page.locator('.cm-editor'))
        await page.keyboard.press('Escape')
        // a rainfall: bars, the 312 mm among them; on a wide screen hovered
        const bars = await chartOf(page, 'precipitation_height')
        await expect(bars).toHaveAttribute('data-chart-kind', 'bar')
        await expect(bars).toHaveAttribute('data-chart-scheme', scheme)
        if (size === 'desktop') {
          // in view first: a page that scrolls under the pointer takes the tooltip away
          await bars.evaluate(element => element.scrollIntoView({ block: 'center' }))
          const tallest = await tallestBar(bars)
          await page.mouse.move(tallest.x, tallest.y)
          await expect(bars.locator('.qc-tip')).toContainText('312 mm')
          await shot(page, `bars-hover-${scheme}-${size}`, bars)
          await page.mouse.move(0, 0)
        }
        else {
          await shot(page, `bars-${scheme}-${size}`, bars)
        }
        // a temperature: lines
        const lines = await chartOf(page, 'temperature_air_mean_2m')
        await expect(lines).toHaveAttribute('data-chart-kind', 'line')
        await shot(page, `lines-${scheme}-${size}`, lines)
        // the highest and the lowest temperature, hovered: both lines in the tooltip
        if (size === 'desktop') {
          const two = await chartOf(page, ['temperature_air_max_2m', 'temperature_air_min_2m'])
          await two.evaluate(element => element.scrollIntoView({ block: 'center' }))
          const box = (await two.boundingBox())!
          await page.mouse.move(box.x + box.width * 0.55, box.y + box.height / 2)
          await expect(two.locator('.qc-tip .qc-tip-row')).toHaveCount(2)
          await shot(page, `lines-hover-two-${scheme}-${size}`, two)
        }
        await context.close()
      })
    }
  }
})
