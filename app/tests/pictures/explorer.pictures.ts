import type { Locator, Page } from '@playwright/test'
import { Buffer } from 'node:buffer'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import process from 'node:process'
import { expect, test } from '@playwright/test'
import { mockBackend } from '../e2e/accessibility/mock-backend'
import { ZINNWALD } from '../helpers/explorer-tour-answers'

// The pictures of `docs/web-app/explorer.md`: DWD's station Zinnwald-Georgenfeld, its daily temperature and rain of
// August 2002, the flood of the tour and of the About's example

const OUT = join(process.cwd(), 'public', 'shots', 'explorer')
const RECORDED = JSON.parse(readFileSync(join(process.cwd(), 'tests', 'pictures', 'zinnwald-values.json'), 'utf8'))
const PATH = '/explorer?provider=dwd&network=observation&resolution=daily&dataset=climate_summary'
  + '&parameters=temperature_air_mean_2m,precipitation_amount&mode=station&stations=05779&startDate=2002-08-01&endDate=2002-08-31'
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
  { screen: 'wide', viewport: { width: 1100, height: 760 }, scale: 1 },
  { screen: 'narrow', viewport: { width: 390, height: 700 }, scale: 2 },
]

async function save(page: Page, name: string, png: Buffer) {
  // the browser encodes the WebP, so that no image library is needed
  const encoder = await page.context().newPage()
  const webp = await encoder.evaluate(async (data) => {
    const image = new Image()
    image.src = `data:image/png;base64,${data}`
    await image.decode()
    const canvas = document.createElement('canvas')
    canvas.width = image.width
    canvas.height = image.height
    canvas.getContext('2d')!.drawImage(image, 0, 0)
    return { url: canvas.toDataURL('image/webp', 0.82), width: image.width, height: image.height }
  }, png.toString('base64'))
  await encoder.close()
  const bytes = Buffer.from(webp.url.split(',')[1]!, 'base64')
  writeFileSync(join(OUT, `${name}.webp`), bytes)
  process.stdout.write(`${name}.webp ${webp.width}x${webp.height} ${bytes.length} bytes\n`)
}

async function shot(page: Page, name: string, target?: Locator) {
  const options = { animations: 'disabled' as const, caret: 'hide' as const }
  await save(page, name, target ? await target.screenshot(options) : await page.screenshot(options))
}

test.beforeAll(() => mkdirSync(OUT, { recursive: true }))

for (const theme of ['light', 'dark'] as const) {
  for (const { screen, viewport, scale } of SCREENS) {
    test.describe(`${screen} ${theme}`, () => {
      test.use({ viewport, deviceScaleFactor: scale, colorScheme: theme, reducedMotion: 'reduce', locale: 'en-GB', timezoneId: 'UTC' })

      test('the Explorer', async ({ page, baseURL }) => {
        await page.context().addCookies([{ name: 'wd_lang_pick', value: 'en', url: baseURL! }])
        await page.clock.setFixedTime(new Date('2026-01-15T12:00:00Z'))
        const backend = await mockBackend(page, baseURL!, {
          coverage: () => ({ metadata: RECORDED.metadata, resolutions: COVERAGE }),
          stations: () => ({ stations: [ZINNWALD] }),
          values: () => ({ metadata: RECORDED.metadata, values: RECORDED.values }),
        })
        await page.goto(PATH)
        const show = page.getByRole('button', { name: 'Show', exact: true })
        await expect(show).toBeEnabled()
        await show.click()
        await expect(page.getByRole('table').first()).toBeVisible()
        await page.getByRole('button', { name: 'Show as chart', exact: true }).click()
        const chart = page.locator('.explorer-chart').first()
        await expect(chart.locator('.xc-canvas[data-drawn="true"] svg').first()).toBeVisible()
        await backend.idle()
        await page.evaluate(() => document.fonts.ready.then(() => {}))

        await shot(page, `data-${screen}-${theme}`, page.locator('[data-tour="data"]'))
        // the top picture: the window scrolled to the result
        await page.getByText('Chart Settings', { exact: true }).first().evaluate(element => window.scrollBy(0, element.getBoundingClientRect().top - 90))
        await page.mouse.move(0, 0)
        await shot(page, `result-${screen}-${theme}`)
        await page.getByRole('button', { name: 'Get this data' }).first().click()
        const dialog = page.getByRole('dialog')
        await expect(dialog).toBeVisible()
        // the Python tab: it names no host, where the link's would be the port the pictures were made on
        await page.getByTestId('get-data-ways').getByText('Python', { exact: true }).click()
        await expect(dialog).toContainText('from wetterdienst')
        await shot(page, `take-${screen}-${theme}`, dialog)
        expect(backend.unanswered).toEqual([])
      })
    })
  }
}
