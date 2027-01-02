import type { Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'
import { mockBackend } from './accessibility/mock-backend'
import { copiedText, stubClipboard } from './clipboard'
import { gotoWaitsForHydration } from './hydration'

// The Heavy-rainfall tool (GH-4500), by its main path in a browser: the point of the link, the table of 22 durations by 9 return periods,
// the curves, the cell outlined on the map, a click on the map that chooses a point, the words for a point outside DWD's grid, depth and
// intensity, a phone and the dark page. The backend is the accessibility spec's mock, which answers `/api/kostra` for a point in the box
// of DWD's grid and with its 400 for one outside it, so nothing here reaches DWD, and the map's tiles are answered with a pixel.

// the server's page is on the screen before the script has taken it over (GH-4668): `goto` returns when it has
gotoWaitsForHydration(test)

const en = JSON.parse(readFileSync(fileURLToPath(new URL('../../i18n/locales/en.json', import.meta.url)), 'utf-8'))

const ZINNWALD = '/kostra?lat=50.7313&lon=13.7516'

async function open(page: Page, baseURL: string, path = ZINNWALD) {
  await page.context().addCookies([{ name: 'wd_lang_pick', value: 'en', url: baseURL }])
  await mockBackend(page, baseURL)
  await page.goto(path)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(en.kostra.title)
}

/** The page does not scroll sideways: the table scrolls in its box, the page never does (WCAG 1.4.10) */
const scrollsSideways = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth > 0)

test.describe('the heavy rainfall on a wide screen', () => {
  test.use({ viewport: { width: 1280, height: 900 } })

  test('shows the table of the point of the link: 22 durations by 9 return periods, the depth with DWD\'s uncertainty under it', async ({ page, baseURL }) => {
    await open(page, baseURL!)
    const table = page.getByTestId('kostra-table')
    await expect(table).toBeVisible()
    await expect(table.locator('tbody tr')).toHaveCount(22)
    await expect(table.locator('thead th[data-years]')).toHaveCount(9)
    // the nine return periods head the columns, side by side in one row (a class of the page's own once stacked them)
    const tops = await table.locator('thead th[data-years]').evaluateAll(cells => cells.map(cell => Math.round(cell.getBoundingClientRect().top)))
    expect(new Set(tops).size).toBe(1)
    await expect(table.locator('tbody tr').first().locator('th')).toHaveText('5 min')
    await expect(table.locator('tbody tr').last().locator('th')).toHaveText('7 d')
    await expect(table.locator('tr[data-minutes="60"] td[data-years="100"] .kostra-uncertainty')).toContainText('±12 %')
    await expect(page.getByTestId('kostra-cell')).toContainText('DWD grid cell 144197')
    await expect(page.getByTestId('kostra-estimate')).toHaveText(/not measurements at the point/)
    await expect(page.getByTestId('kostra-credit')).toContainText('Source: Deutscher Wetterdienst')
  })

  test('draws nine curves with a legend, and reads the values of a duration by the keys', async ({ page, baseURL }) => {
    await open(page, baseURL!)
    const chart = page.getByTestId('kostra-chart')
    await expect(chart.locator('[data-drawn="true"] svg')).toBeVisible()
    await expect(page.locator('.kostra-legend-item')).toHaveText(['1', '2', '3', '5', '10', '20', '30', '50', '100'])
    // the axis is labelled in min, h and d
    const axis = await chart.locator('svg text').allTextContents()
    for (const label of ['5 min', '15 min', '1 h', '6 h', '1 d', '7 d'])
      expect(axis).toContain(label)
    await page.getByTestId('kostra-stage').focus()
    await page.keyboard.press('Home')
    await expect(page.getByTestId('kostra-readout-title')).toHaveText('5 min')
    await page.keyboard.press('ArrowRight')
    await expect(page.getByTestId('kostra-readout-title')).toHaveText('10 min')
    await page.keyboard.press('Escape')
    await expect(page.getByTestId('kostra-readout')).toHaveCount(0)
  })

  test('outlines the cell on the map and marks the point', async ({ page, baseURL }) => {
    await open(page, baseURL!)
    await expect(page.getByTestId('kostra-table')).toBeVisible()
    await expect(page.getByRole('img', { name: en.kostra.pointMarker })).toHaveCount(1)
    // the cell is one polygon of the map's own pane
    await expect(page.locator('.leaflet-station-marks-pane path').first()).toBeVisible()
  })

  test('switches between the depth and the intensity, which change the table and the chart and keep the uncertainty', async ({ page, baseURL }) => {
    await open(page, baseURL!)
    const cell = page.locator('tr[data-minutes="60"] td[data-years="100"]')
    const depth = await cell.locator('.kostra-value').textContent()
    await page.getByRole('radio', { name: /^Intensity/ }).click()
    await expect(cell.locator('.kostra-value')).not.toHaveText(depth!)
    await expect(cell.locator('.kostra-uncertainty')).toContainText('±12 %')
    await expect(page.locator('.kostra-corner-unit')).toHaveText('l/(s·ha)')
    await page.getByRole('radio', { name: /^Depth/ }).click()
    await expect(cell.locator('.kostra-value')).toHaveText(depth!)
  })

  test('switches the version of KOSTRA-DWD: the older one has 18 durations, an intensity derived from the depth and no uncertainty, and goes to the link', async ({ page, baseURL }) => {
    await open(page, baseURL!)
    await expect(page.getByTestId('kostra-edition')).toHaveText('KOSTRA-DWD-2020')
    await page.getByTestId('kostra-version').getByRole('radio', { name: /^2010R/ }).click()
    await expect(page.getByTestId('kostra-edition')).toHaveText('KOSTRA-DWD-2010R')
    await expect(page).toHaveURL(/version=2010R/)
    await expect(page.getByTestId('kostra-table').locator('tbody tr')).toHaveCount(18)
    await expect(page.getByTestId('kostra-table').locator('tbody tr').last().locator('th')).toHaveText('3 d')
    await expect(page.getByTestId('kostra-no-uncertainty-note')).toBeVisible()
    await expect(page.getByRole('radio', { name: /^Intensity/ })).toHaveCount(1)
    await expect(page.locator('.kostra-uncertainty')).toHaveCount(0)
    await page.getByTestId('kostra-version').getByRole('radio', { name: /^2020/ }).click()
    await expect(page.getByTestId('kostra-table').locator('tbody tr')).toHaveCount(22)
    await expect(page).not.toHaveURL(/version=/)
  })

  test('takes a click on the map as the point: it is in the link, and the table is that of its cell', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/kostra')
    await expect(page.getByTestId('tool-placeholder')).toBeVisible()
    const map = page.getByRole('application', { name: en.kostra.mapLabel })
    await expect(map).toBeVisible()
    await map.click({ position: { x: 200, y: 120 } })
    await expect(page).toHaveURL(/\/kostra\?lat=[\d.]+&lon=[\d.]+$/)
    await expect(page.getByTestId('kostra-table')).toBeVisible()
    await expect(page.getByTestId('kostra-point')).toContainText(en.kostra.pointLabel)
  })

  test('draws the cell under the marker of the point, also where the cell comes after the point (after a click on the map): ring and dot over the box', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/kostra')
    await page.getByRole('application', { name: en.kostra.mapLabel }).click({ position: { x: 200, y: 120 } })
    await expect(page.getByTestId('kostra-table')).toBeVisible()
    // the cell is the path of the sun's yellow, and the marker two paths of white and navy; Leaflet draws them in the order they were added
    await expect(page.locator('.leaflet-station-marks-pane path[fill="#ffc93c"]')).toHaveCount(1)
    const order = await page.locator('.leaflet-station-marks-pane svg path').evaluateAll(paths => paths.map(path => path.getAttribute('fill')))
    expect(order[0], 'the cell is the first path of the pane, so under the marker').toBe('#ffc93c')
    expect(order.length).toBe(3)
    // and once more, after the table of the cell has come and the box has been drawn again for a second point. The answer is held, so that
    // the old box is gone before the new one is waited for: it is taken off while its cell is asked for, and a count made before would be met
    // by the old one, and the order then read with no box at all (GH-5008)
    let release!: () => void
    const held = new Promise<void>((resolve) => {
      release = resolve
    })
    await page.route('**/api/kostra?*', async (route) => {
      await held
      await route.fallback()
    })
    await page.getByRole('application', { name: en.kostra.mapLabel }).click({ position: { x: 260, y: 150 } })
    await expect(page.locator('.leaflet-station-marks-pane path[fill="#ffc93c"]')).toHaveCount(0)
    release()
    await expect(page.locator('.leaflet-station-marks-pane path[fill="#ffc93c"]')).toHaveCount(1)
    const again = await page.locator('.leaflet-station-marks-pane svg path').evaluateAll(paths => paths.map(path => path.getAttribute('fill')))
    expect(again[0]).toBe('#ffc93c')
  })

  test('takes the position of "Use my location" as the point and keeps it out of the address, which only a press of Share writes out', async ({ page, context, baseURL }) => {
    await context.grantPermissions(['geolocation'])
    await context.setGeolocation({ latitude: 50.7313, longitude: 13.7516 })
    await open(page, baseURL!, '/kostra')
    await page.getByTestId('use-my-location-button').click()
    await expect(page.getByTestId('kostra-table')).toBeVisible()
    await expect(page.getByTestId('kostra-point')).toContainText('Your position')
    await expect(page.getByTestId('share-button')).toBeVisible()
    // the address holds nothing of it
    expect(new URL(page.url()).search).toBe('')
    // a point chosen on the map is in the address, as it was
    await page.getByRole('application', { name: en.kostra.mapLabel }).click({ position: { x: 200, y: 120 } })
    await expect(page).toHaveURL(/\/kostra\?lat=[\d.]+&lon=[\d.]+$/)
  })

  test('puts nothing of the reader\'s position into a link made while the tour shows its example', async ({ page, context, baseURL }) => {
    await context.grantPermissions(['geolocation'])
    await context.setGeolocation({ latitude: 50.7313, longitude: 13.7516 })
    await stubClipboard(page)
    await open(page, baseURL!, '/kostra')
    await page.getByTestId('use-my-location-button').click()
    await expect(page.getByTestId('kostra-table')).toBeVisible()
    await page.getByTestId('tour-start').first().click()
    await expect(page.getByTestId('tour-hint')).toBeVisible()
    // the button is behind the tour's shade for a pointer, and within reach of the keys
    await page.getByTestId('share-button').press('Enter')
    await expect.poll(async () => await copiedText(page)).toMatch(/\/kostra$/)
    // after the tour the reader's point is theirs to share again
    await page.getByTestId('tour-end').click()
    await expect(page.getByTestId('kostra-point')).toContainText('Your position')
    await page.getByTestId('share-button').press('Enter')
    await expect.poll(async () => await copiedText(page)).toMatch(/\/kostra\?lat=50\.73\d*&lon=13\.75\d*$/)
  })

  test('says in words that a point outside the grid has no values: a note, no alert', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/kostra?lat=40&lon=3')
    const note = page.getByTestId('kostra-outside')
    await expect(note).toContainText('There is no design rainfall for this point')
    await expect(page.getByRole('alert')).toHaveCount(0)
    await expect(page.getByTestId('kostra-table')).toHaveCount(0)
    // the map is at the point, so a click there is another point outside the grid: it is in the link, and is told the same way
    await page.getByRole('application', { name: en.kostra.mapLabel }).click({ position: { x: 100, y: 100 } })
    await expect(page).not.toHaveURL(/lat=40&/)
    await expect(note).toBeVisible()
  })

  test('is in the dark page too: the table and the curves are drawn in the colours of the night', async ({ page, baseURL }) => {
    await page.emulateMedia({ colorScheme: 'dark' })
    await page.addInitScript(() => localStorage.setItem('nuxt-color-mode', 'dark'))
    await open(page, baseURL!)
    await expect(page.locator('html')).toHaveClass(/dark/)
    await expect(page.getByTestId('kostra-chart').locator('[data-chart-scheme="dark"]')).toBeVisible()
    await expect(page.getByTestId('kostra-table')).toBeVisible()
  })
})

test.describe('the heavy rainfall on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 } })

  test('does not scroll the page sideways: the table scrolls in its own box, which the keyboard reaches', async ({ page, baseURL }) => {
    await open(page, baseURL!)
    await expect(page.getByTestId('kostra-table')).toBeVisible()
    expect(await scrollsSideways(page)).toBe(false)
    const box = page.getByTestId('kostra-table-scroll')
    expect(await box.evaluate(el => el.scrollWidth > el.clientWidth)).toBe(true)
    await box.focus()
    await expect(box).toBeFocused()
    // the durations stay at the left edge while the table is scrolled
    await box.evaluate(el => el.scrollTo({ left: 400 }))
    const first = await page.locator('tbody th.kostra-duration').first().boundingBox()
    const edge = await box.boundingBox()
    expect(Math.abs(first!.x - edge!.x)).toBeLessThan(3)
  })

  // GH-4870: the box of the table scrolls up and down, so the tour brings the row it marks into it
  test('shows the marked cell of the tour after the table was scrolled down', async ({ page, baseURL }) => {
    await open(page, baseURL!)
    await expect(page.getByTestId('kostra-table')).toBeVisible()
    await page.getByTestId('tour-start').click()
    const hint = page.getByTestId('tour-hint')
    for (const at of [1, 2, 3]) {
      await expect(hint).toContainText(`Step ${at} of 4`)
      if (at === 3)
        await page.getByTestId('kostra-table-scroll').last().evaluate(el => el.scrollTo({ top: el.scrollHeight }))
      await page.getByTestId('tour-next').click()
    }
    await expect(hint).toContainText('Step 4 of 4')
    await expect(page.locator('tr[data-minutes="60"] td[data-years="100"]').last()).toBeInViewport()
  })

  // GH-4870
  test('keeps the heads of the columns at the top of the table while it is scrolled down', async ({ page, baseURL }) => {
    await open(page, baseURL!)
    await expect(page.getByTestId('kostra-table')).toBeVisible()
    const box = page.getByTestId('kostra-table-scroll')
    // the box has a height of its own, so that it is what scrolls
    await box.evaluate(el => el.scrollTo({ top: el.scrollHeight }))
    expect(await box.evaluate(el => el.scrollTop)).toBeGreaterThan(200)
    const edge = (await box.boundingBox())!
    const head = (await page.locator('.kostra-table thead th[data-years="100"]').boundingBox())!
    expect(Math.abs(head.y - edge.y)).toBeLessThan(3)
  })

  test('has the chart in the column of the page, under its legend: the left edge of the curves is the legend\'s, and the map\'s box does not move it', async ({ page, baseURL }) => {
    await open(page, baseURL!)
    await expect(page.getByTestId('kostra-chart').locator('[data-drawn="true"] svg')).toBeVisible()
    const edges = await page.evaluate(() => {
      const left = (selector: string) => document.querySelector(selector)!.getBoundingClientRect().left
      return { legend: left('.kostra-legend'), svg: left('.kostra-plot svg'), stage: left('[data-testid="kostra-stage"]'), table: left('[data-testid="kostra-table-scroll"]'), map: left('.kostra-map-stage') }
    })
    expect(Math.abs(edges.svg - edges.legend), `the curves at ${edges.svg}px, their legend at ${edges.legend}px`).toBeLessThanOrEqual(1)
    expect(Math.abs(edges.stage - edges.legend)).toBeLessThanOrEqual(1)
    // the chart is in the page's column, as the table is; the map alone runs to the window's edge
    expect(Math.abs(edges.stage - edges.table)).toBeLessThanOrEqual(1)
    expect(edges.map).toBeLessThanOrEqual(1)
    expect(edges.stage).toBeGreaterThan(8)
  })

  test('has the heavy rainfall in the Menu and not in the bar of four', async ({ page, baseURL }) => {
    await open(page, baseURL!)
    const bar = page.getByRole('navigation', { name: en.shell.mainNav })
    expect(await bar.locator('li').allInnerTexts()).toEqual([en.nav.meteogram, en.nav.explorer, en.nav.stripes, en.nav.radar, en.header.menu])
    await page.getByRole('button', { name: en.header.menu, exact: true }).click()
    await expect(page.getByRole('dialog', { name: en.header.menu }).getByRole('link', { name: en.nav.kostra })).toHaveAttribute('aria-current', 'page')
  })

  test('does not scroll sideways for a point outside the grid either', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/kostra?lat=40&lon=3')
    await expect(page.getByTestId('kostra-outside')).toBeVisible()
    expect(await scrollsSideways(page)).toBe(false)
  })
})
