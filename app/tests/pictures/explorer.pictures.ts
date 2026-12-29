import type { Locator, Page } from '@playwright/test'
import { Buffer } from 'node:buffer'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import process from 'node:process'
import { expect, test } from '@playwright/test'
import { mockBackend } from '../e2e/accessibility/mock-backend'
import { REAL_MAP, serveTiles, tileCounts } from './tiles'

// The pictures of `docs/web-app/explorer.md`: DWD's station Zinnwald-Georgenfeld, its daily temperature and rain of
// August 2002, the flood of the tour and of the About's example.
//
// The data is recorded. The map's tiles are a stand-in, and OpenStreetMap's own with `--real-map` alone (tiles.ts)

const OUT = join(process.cwd(), 'public', 'shots', 'explorer')
const RECORDED = JSON.parse(readFileSync(join(process.cwd(), 'tests', 'pictures', 'zinnwald-values.json'), 'utf8'))
// the real stations around it, for the map
const STATIONS = JSON.parse(readFileSync(join(process.cwd(), 'tests', 'pictures', 'zinnwald-stations.json'), 'utf8')).stations
function path(parameters: string) {
  return '/explorer?provider=dwd&network=observation&resolution=daily&dataset=climate_summary'
    + `&parameters=${parameters}&mode=station&stations=05779&startDate=2002-08-01&endDate=2002-08-31`
}
const COVERAGE = {
  daily: {
    description: null,
    datasets: {
      climate_summary: {
        description: 'Daily station observations (temperature, pressure, precipitation, sunshine duration, etc.) for Germany.',
        parameters: [
          { name: 'temperature_air_mean_2m', name_original: 'tmk', unit_type: 'temperature', unit: 'degree_celsius', unit_symbol: '°C', description: 'Daily mean of temperature at 2 m height.', aggregation: 'mean' },
          { name: 'precipitation_amount', name_original: 'rsk', unit_type: 'precipitation', unit: 'millimeter', unit_symbol: 'mm', description: 'Daily precipitation height.', aggregation: 'sum' },
        ],
      },
    },
  },
}

/** A screen: its name in the file, the window and the pixels per CSS pixel */
const SCREENS = [
  { screen: 'wide', viewport: { width: 1100, height: 1200 }, scale: 1 },
  { screen: 'narrow', viewport: { width: 390, height: 1100 }, scale: 2 },
]

async function save(page: Page, name: string, png: Buffer) {
  // the browser encodes the WebP, so that no image library is needed
  const encoder = await page.context().newPage()
  // a map is busy and takes more bytes for the same look
  const webp = await encoder.evaluate(async ({ data, quality }) => {
    const image = new Image()
    image.src = `data:image/png;base64,${data}`
    await image.decode()
    const canvas = document.createElement('canvas')
    canvas.width = image.width
    canvas.height = image.height
    canvas.getContext('2d')!.drawImage(image, 0, 0)
    return { url: canvas.toDataURL('image/webp', quality), width: image.width, height: image.height }
  }, { data: png.toString('base64'), quality: name.startsWith('map-') ? 0.75 : 0.82 })
  await encoder.close()
  const bytes = Buffer.from(webp.url.split(',')[1]!, 'base64')
  // a map of stand-in tiles is for the eye of whoever works on the pictures: the page keeps the one with the real map
  const standIn = name.startsWith('map-') && !REAL_MAP
  const folder = standIn ? join(process.cwd(), 'test-results', 'stand-in-maps') : OUT
  mkdirSync(folder, { recursive: true })
  writeFileSync(join(folder, `${name}.webp`), bytes)
  process.stdout.write(`${name}.webp ${webp.width}x${webp.height} ${bytes.length} bytes\n`)
}

interface Clip { x: number, y: number, width: number, height: number }

async function shot(page: Page, name: string, clip: Clip) {
  await save(page, name, await page.screenshot({ animations: 'disabled', caret: 'hide', clip }))
}

/** The part of the window from the top of `from` to the bottom of `to`, in the width of `from` */
async function between(from: Locator, to: Locator, below = 0): Promise<Clip> {
  const [first, last] = [(await from.boundingBox())!, (await to.boundingBox())!]
  return { x: first.x, y: first.y, width: first.width, height: last.y + last.height + below - first.y }
}

test.beforeAll(() => mkdirSync(OUT, { recursive: true }))

for (const theme of ['light', 'dark'] as const) {
  for (const { screen, viewport, scale } of SCREENS) {
    test.describe(`${screen} ${theme}`, () => {
      test.use({ viewport, deviceScaleFactor: scale, colorScheme: theme, reducedMotion: 'reduce', locale: 'en-GB', timezoneId: 'UTC' })

      test('the Explorer', async ({ page, baseURL }) => {
        // a map to load and a chart to draw: more than the usual 30 seconds on a busy machine
        test.setTimeout(180_000)
        await page.context().addCookies([{ name: 'wd_lang_pick', value: 'en', url: baseURL! }])
        await page.clock.setFixedTime(new Date('2026-01-15T12:00:00Z'))
        // one parameter where the page's address asks for one, as the backend would answer
        let asked: string[] = []
        const backend = await mockBackend(page, baseURL!, {
          coverage: () => ({ metadata: RECORDED.metadata, resolutions: COVERAGE }),
          stations: () => ({ stations: STATIONS }),
          values: () => ({ metadata: RECORDED.metadata, values: RECORDED.values.filter((row: { parameter: string }) => asked.includes(row.parameter)) }),
        })
        // 10: the station's surroundings, where the zooming below ends
        await serveTiles(page, 10)
        const open = async (parameters: string) => {
          asked = parameters.split(',')
          await page.goto(path(parameters))
          // Leaflet fades a tile in by the clock, which stands still here: the tiles are shown at once
          await page.addStyleTag({ content: '.leaflet-tile { opacity: 1 !important; }' })
          const show = page.getByRole('button', { name: 'Show', exact: true })
          await expect(show).toBeEnabled()
          return show
        }
        const rendered = async () => {
          await backend.idle()
          await page.evaluate(() => document.fonts.ready.then(() => {}))
          await page.mouse.move(0, 0)
        }

        const show = await open('temperature_air_mean_2m,precipitation_amount')
        await rendered()
        // the choice of the data, in the narrow layout on both screens: the page shows it small
        if (screen === 'narrow') {
          const data = page.locator('[data-tour="data"]')
          await data.scrollIntoViewIfNeeded()
          await shot(page, `data-${theme}`, await between(data, data))
        }

        // the map with the stations around the chosen one
        const place = page.locator('[data-tour="place"]')
        await place.getByRole('radiogroup').first().getByText('Map', { exact: true }).click()
        await page.getByRole('button', { name: 'Center on selected station' }).click()
        // from the closest zoom out to the station's surroundings: with Shift the button takes three levels at once
        for (const modifiers of [['Shift'], ['Shift'], [], []] as const) {
          await page.getByRole('button', { name: 'Zoom out' }).click({ modifiers: [...modifiers] })
          await page.waitForTimeout(600)
        }
        await expect(place.locator('img.leaflet-tile-loaded').first()).toBeVisible()
        await expect(place.locator('img.leaflet-tile:not(.leaflet-tile-loaded)')).toHaveCount(0)
        await page.waitForTimeout(1000)
        await rendered()
        await place.scrollIntoViewIfNeeded()
        await shot(page, `map-${screen}-${theme}`, await between(place, place.getByRole('button', { name: /^Remove Zinnwald/ }), 20))

        await show.click()
        await expect(page.getByRole('table').first()).toBeVisible()
        await page.getByRole('button', { name: 'Show as chart', exact: true }).click()
        // a chart for each parameter, each with an axis of its own
        await page.getByRole('checkbox', { name: 'Facet by parameter' }).click()
        const charts = page.locator('.explorer-chart')
        await expect(charts).toHaveCount(2)
        for (const chart of await charts.all())
          await expect(chart.locator('.xc-canvas[data-drawn="true"] svg').first()).toBeVisible()
        await rendered()
        // the top picture: the header, which names the tool, and under it the result, from the switch of its views on.
        // On a phone it is one screen, as tall as to end under the first chart, with the bar that names the tool below
        if (screen === 'narrow')
          await page.setViewportSize({ width: viewport.width, height: 704 })
        const toggle = page.locator('[data-tour="view"]')
        const under = async (gap: number) => toggle.evaluate((element, gap) => window.scrollBy(0, element.getBoundingClientRect().top - gap), gap)
        // down to below the result and a little up again: a phone's header hides on the way down and comes back on the way up
        await under(0)
        await page.waitForTimeout(400)
        await under(screen === 'narrow' ? 54 : 76)
        await page.waitForTimeout(800)
        const card = (await page.locator('[data-tour="result"]').boundingBox())!
        await shot(page, `result-${screen}-${theme}`, { x: 0, y: 0, width: viewport.width, height: screen === 'narrow' ? 704 : card.y + card.height + 12 })
        await page.setViewportSize(viewport)

        await (await open('precipitation_amount')).click()
        await expect(page.getByRole('table').first()).toBeVisible()
        await rendered()
        await page.getByRole('button', { name: 'Get this data' }).first().click()
        const dialog = page.getByRole('dialog')
        await expect(dialog).toBeVisible()
        // the Python tab: it names no host, where the link's would be the port the pictures were made on
        await page.getByTestId('get-data-ways').getByText('Python', { exact: true }).click()
        await expect(dialog).toContainText('from wetterdienst')
        const code = dialog.locator('pre')
        // a phone's dialog scrolls a long line sideways, which a picture cannot: its lines are wrapped here
        if (screen === 'narrow')
          await code.evaluate(element => Object.assign((element as HTMLElement).style, { whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', fontSize: '10px' }))
        await page.waitForTimeout(500)
        await shot(page, `take-${screen}-${theme}`, await between(dialog, code, 16))
        expect(backend.unanswered).toEqual([])
        // a run that shows no tile of this level has zoomed elsewhere, and a real one would show the stand-in
        expect(tileCounts().wanted).toBeGreaterThan(0)
        const { wanted, downloaded } = tileCounts()
        process.stdout.write(`map tiles of this run so far: ${wanted} shown, ${downloaded} downloaded from OpenStreetMap\n`)
      })
    })
  }
}
