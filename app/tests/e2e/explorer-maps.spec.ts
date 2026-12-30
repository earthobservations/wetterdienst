import type { Page } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'
import { mockBackend } from './accessibility/mock-backend'
import { WCAG_TAGS } from './accessibility/scan'
import { gotoWaitsForHydration } from './hydration'

// The Explorer's two maps of an interpolation and a summary (GH-5204): the point is chosen on one, the stations used are shown on the other, which
// asks for them only once it is opened. The backend is a mock, the map's tiles a pixel.

gotoWaitsForHydration(test)

const STATIONS = [
  { station_id: '00001', name: 'Alpha', latitude: 50.1, longitude: 8.9, elevation: 100 },
  { station_id: '00002', name: 'Beta', latitude: 49.95, longitude: 9.0, elevation: 200 },
  { station_id: '00003', name: 'Gamma', latitude: 49.95, longitude: 8.8, elevation: 300 },
]
const day = (n: number) => `2022-01-0${n}T00:00:00+00:00`
const rows = [1, 2, 3].map(n => ({ station_id: 'ebc1dbae', resolution: 'daily', dataset: 'climate_summary', parameter: 'temperature_air_mean_2m', timestamp: day(n), value: n + 0.5, distance_mean: 11, taken_station_ids: ['00001', '00002', '00003'], quality_flags: null }))

const QUERY = 'provider=dwd&network=observation&resolution=daily&dataset=climate_summary&parameters=temperature_air_mean_2m&interpolationSource=manual'
const RESULT = `/explorer?${QUERY}&mode=interpolation&lat=50&lon=8.9&startDate=2022-01-01&endDate=2022-01-03`

/** A pressure brought to a height, whose column and texts are the widest the table has */
const PRESSURE = {
  metadata: { parameters: [{ dataset: 'climate_summary', name: 'pressure_air_site_mean', unit_symbol: 'hPa' }], request: { elevation: 800, elevation_corrected: ['daily/climate_summary/pressure_air_site_mean'] } },
  values: [{ ...rows[0]!, parameter: 'pressure_air_site_mean', value: 915.0485 }],
}

/** The hosts the app's tiles come from (`{s}.tile.openstreetmap.org`, utils/map-tiles.ts) */
const TILE_HOSTS = new Set(['a', 'b', 'c'].map(server => `${server}.tile.openstreetmap.org`))

async function backend(page: Page, baseURL: string, corrected = false) {
  const asked: URL[] = []
  const tiles: string[] = []
  page.on('request', (request) => {
    if (TILE_HOSTS.has(new URL(request.url()).hostname))
      tiles.push(request.url())
  })
  await mockBackend(page, baseURL, {
    interpolate: () => corrected ? PRESSURE : ({ metadata: { parameters: [{ dataset: 'climate_summary', name: 'temperature_air_mean_2m', unit_symbol: '°C' }] }, values: rows }),
    values: (url) => {
      asked.push(url)
      return { stations: STATIONS, values: STATIONS.map((station, i) => ({ station_id: station.station_id, timestamp: url.searchParams.get('timestamp'), value: i + 1 })) }
    },
  })
  return { asked, tiles }
}

async function show(page: Page) {
  await page.goto(RESULT)
  // Show scrolls smoothly to its answer unless less motion is asked for, and a press on what is in the result can be lost during the scroll (GH-5306)
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.locator('[data-tour="show"]').click()
  await expect(page.getByTestId('estimate-map-toggle')).toBeVisible()
}

test('the point is set by a click on the map, and by the keyboard', async ({ page, baseURL }) => {
  const { tiles } = await backend(page, baseURL!)
  await page.goto(`/explorer?${QUERY}&mode=interpolation`)
  const toggle = page.getByTestId('point-map-toggle')
  await expect(toggle).toHaveAttribute('aria-expanded', 'false')
  expect(tiles).toEqual([])

  await toggle.click()
  // the filter of the requests does see the tiles, so that the empty lists above and below mean something
  await expect.poll(() => tiles.length).toBeGreaterThan(0)
  const map = page.getByTestId('point-map').locator('.leaflet-container')
  await expect(map).toBeVisible()
  await map.click({ position: { x: 200, y: 100 } })
  await expect(page).toHaveURL(/lat=-?[\d.]+&lon=-?[\d.]+/)
  await expect(page.getByTestId('point-map-height')).toBeVisible()
  await expect(page.getByTestId('point-map-status')).toContainText('Point set')
  await expect(page.locator('.live-estimate-point')).toHaveCount(1)

  // the arrow keys move the map, and the button picks what is in its middle
  const centre = page.getByTestId('point-map-centre')
  const clicked = new URL(page.url()).searchParams.get('lon')
  await centre.press('Enter')
  await expect.poll(() => new URL(page.url()).searchParams.get('lon')).not.toBe(clicked)
  const before = new URL(page.url()).searchParams.get('lon')
  // again until the map has got there: the keys pan it over a moment
  await expect(async () => {
    await map.focus()
    await page.keyboard.press('ArrowRight')
    await page.keyboard.press('ArrowRight')
    await centre.press('Enter')
    expect(new URL(page.url()).searchParams.get('lon')).not.toBe(before)
  }).toPass()
})

test('the stations of a result are shown with their weights, asked for once the map is opened', async ({ page, baseURL }) => {
  const { asked, tiles } = await backend(page, baseURL!)
  await show(page)
  expect(asked).toEqual([])
  expect(tiles).toEqual([])

  await page.getByTestId('estimate-map-toggle').click()
  const table = page.getByTestId('estimate-map-table')
  await expect(table).toContainText('Alpha')
  await expect(table).toContainText('%')
  await expect(page.getByTestId('estimate-map').locator('.live-estimate-weight')).toHaveCount(3)
  await expect(page.getByTestId('estimate-map-value')).toHaveText('1.5 °C')
  expect(asked).toHaveLength(1)

  // by the keyboard
  await page.getByTestId('estimate-map-slider').focus()
  await page.keyboard.press('ArrowRight')
  await expect(page.getByTestId('estimate-map-value')).toHaveText('2.5 °C')
  expect(asked).toHaveLength(2)
  expect(asked[1]!.searchParams.get('timestamp')).toBe(day(2))

  // a new answer leaves the map open
  await page.locator('input[type="date"]').nth(1).fill('2022-01-02')
  await page.locator('[data-tour="show"]').click()
  // asked anew for the new answer, which only an open map does
  await expect.poll(() => asked.length).toBe(3)
  await expect(page.getByTestId('estimate-map-table')).toContainText('Alpha')
})

for (const scheme of ['light', 'dark'] as const) {
  test(`neither map breaks a rule of WCAG 2.2 AA in the ${scheme} theme`, async ({ page, baseURL }) => {
    await page.addInitScript(mode => localStorage.setItem('nuxt-color-mode', mode), scheme)
    await backend(page, baseURL!)
    await show(page)
    await page.getByTestId('point-map-toggle').click()
    await page.getByTestId('estimate-map-toggle').click()
    await expect(page.getByTestId('estimate-map-table')).toContainText('Alpha')
    await expect(page.getByTestId('point-map').locator('.leaflet-container')).toBeVisible()
    const found = await new AxeBuilder({ page }).include('[data-testid="point-map"]').include('[data-testid="estimate-map"]').withTags(WCAG_TAGS).exclude('.leaflet-control-attribution').analyze()
    expect(found.violations.map(violation => `${violation.id}: ${violation.nodes.map(node => node.target).join()}`)).toEqual([])
  })
}

test('at 320 px nothing is wider than the page', async ({ page, baseURL }) => {
  await page.setViewportSize({ width: 320, height: 700 })
  await backend(page, baseURL!)
  await show(page)
  await page.getByTestId('point-map-toggle').click()
  await page.getByTestId('estimate-map-toggle').click()
  await expect(page.getByTestId('estimate-map-table')).toContainText('Alpha')
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0)
  const table = await page.getByTestId('estimate-map-table').boundingBox()
  expect(table!.x + table!.width).toBeLessThanOrEqual(320)
})

// the three widest headers of the locales
for (const [width, locale] of [[320, 'de'], [320, 'pl'], [320, 'nl'], [390, 'de'], [1280, 'de']] as const) {
  test(`at ${width} px the table with the values at the elevation stays in its card (${locale})`, async ({ page, baseURL }) => {
    await page.setViewportSize({ width, height: 800 })
    await backend(page, baseURL!, true)
    await page.goto(`/${locale}${RESULT}&elevation=800`)
    // Show scrolls smoothly to its answer unless less motion is asked for, and a press on what is in the result can be lost during the scroll (GH-5306)
    await page.emulateMedia({ reducedMotion: 'reduce' })
    await page.locator('[data-tour="show"]').click()
    await page.getByTestId('estimate-map-toggle').click()
    const table = page.getByTestId('estimate-map-table')
    await expect(table).toContainText('Alpha')
    await expect(table).toContainText('915,05 hPa')
    const inside = await table.evaluate((el) => {
      const box = el.parentElement!.getBoundingClientRect()
      return el.getBoundingClientRect().right - box.right
    })
    expect(inside).toBeLessThanOrEqual(0.5)
  })
}
