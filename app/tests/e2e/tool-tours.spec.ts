import type { Page } from '@playwright/test'
import type { Handlers } from './accessibility/mock-backend'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'
import { TOUR_HISTORY, TOUR_QUERY_VALUES, TOUR_STATIONS } from '../helpers/tool-tour-answers'
import { ApiFailure, defaultHandlers, mockBackend } from './accessibility/mock-backend'
import { gotoWaitsForHydration } from './hydration'
import { tourCodeAsked } from './tour-code'

// The guided tours of the Query page, the Map, the History and the Heavy rainfall (GH-5035), on a desktop's window and a
// phone's, with the API answered by the mock backend. What the tours share is `explorer-tour.spec.ts`'s.

gotoWaitsForHydration(test)

const en = JSON.parse(readFileSync(fileURLToPath(new URL('../../i18n/locales/en.json', import.meta.url)), 'utf-8'))

const sizes = { desktop: { width: 1280, height: 900 }, phone: { width: 390, height: 780 } }

async function open(page: Page, baseURL: string, path: string, broken: { source: boolean } = { source: false }) {
  await page.context().addCookies([{ name: 'wd_lang_pick', value: 'en', url: baseURL }])
  const defaults = defaultHandlers()
  const down = () => new ApiFailure(500, 'The source did not answer')
  const handlers: Handlers = {
    stations: (url, route) => url.searchParams.get('network') === 'observation'
      ? { stations: TOUR_STATIONS }
      : defaults.stations!(url, route),
    values: (url, route) => url.searchParams.get('network') === 'observation'
      ? broken.source ? down() : { values: TOUR_QUERY_VALUES }
      : defaults.values!(url, route),
    history: () => broken.source ? down() : TOUR_HISTORY,
    kostra: (url, route) => broken.source ? down() : defaults.kostra!(url, route),
    alerts: (url, route) => broken.source ? down() : defaults.alerts!(url, route),
  }
  await mockBackend(page, baseURL, handlers)
  await page.goto(path)
}

const hint = (page: Page) => page.getByTestId('tour-hint')
const next = (page: Page) => page.getByTestId('tour-next')

/** The browser's database of the Query page is loaded and started in this time */
const SLOW = { timeout: 30_000 }

async function step(page: Page, at: number, total: number, title: string) {
  await expect(hint(page)).toContainText(`Step ${at} of ${total}`)
  await expect(hint(page).getByRole('heading', { name: title })).toBeVisible()
  await expect(next(page)).not.toHaveAttribute('aria-disabled', 'true', SLOW)
}

const TOURS = [
  { tool: 'query', path: '/query', steps: ['example', 'names', 'run', 'result', 'take'] },
  { tool: 'map', path: '/map', steps: ['layers', 'station', 'values', 'warnings'] },
  { tool: 'history', path: '/history', steps: ['station', 'show', 'moves', 'instruments', 'gaps'] },
  { tool: 'kostra', path: '/kostra', steps: ['point', 'cell', 'table', 'tolerance'] },
] as const

/** What the reader finds in the marked area of the step, by its number */
const MARKED: Record<string, Record<number, (page: Page) => Promise<void>>> = {
  query: {
    4: async page => expect(page.getByTestId('query-result').getByRole('cell', { name: 'Potsdam' }).first()).toBeAttached(),
  },
  map: {
    2: async page => expect(page.getByTestId('map-station-name')).toHaveText('Hamburg-Fuhlsbüttel'),
    4: async page => expect(page.getByTestId('map-warnings-chip')).toHaveAttribute('aria-pressed', 'true'),
  },
  history: {
    3: async page => expect(page.locator('[data-tour="history-geography"] table')).toBeVisible(),
    4: async page => expect(page.locator('[data-tour="history-device"] table')).toBeVisible(),
    5: async page => expect(page.locator('[data-tour="history-missing_data"] table').first()).toBeVisible(),
  },
  kostra: {
    4: async page => expect(page.locator('tr[data-minutes="60"] td[data-years="100"]')).toBeInViewport(),
  },
}

for (const [device, viewport] of Object.entries(sizes)) {
  for (const { tool, path, steps } of TOURS) {
    test.describe(`the tour of ${tool} on a ${device}`, () => {
      test.use({ viewport })

      test('leads through its steps and gives the page back', async ({ page, baseURL }) => {
        test.slow(tool === 'query')
        const tourCode = tourCodeAsked(page)
        await open(page, baseURL!, path)
        const start = page.getByTestId('tour-start')
        await expect(start).toHaveCount(1)
        // the History writes the source it starts with into its address once its lists are in, which may be after the button
        if (tool === 'history')
          await expect(page).toHaveURL(/\?provider=dwd&network=observation$/)
        const address = page.url()
        const remembered = () => page.evaluate(() => JSON.stringify(Object.entries(window.localStorage).filter(([key]) => key !== 'nuxt-color-mode').sort()))
        const before = await remembered()
        expect(tourCode).toEqual([])
        await start.click()
        await expect.poll(() => tourCode.length).toBeGreaterThan(0)
        for (const [at, key] of steps.entries()) {
          await step(page, at + 1, steps.length, en.tour[tool][key].title)
          await expect(hint(page)).toBeFocused()
          await expect(page.getByTestId('tour-ring')).toBeVisible()
          await MARKED[tool]![at + 1]?.(page)
          // what a narrow window is told: where the panel is, and on a phone that a table goes sideways
          if (tool === 'map' && at === 1)
            await expect(hint(page)).toContainText(device === 'phone' ? en.tour.map.station.textBelow : en.tour.map.station.text)
          if (tool === 'history' && at > 1)
            await expect(hint(page).getByText(en.tour.history[key].swipe)).toHaveCount(device === 'phone' ? 1 : 0)
          await next(page).click()
        }
        await expect(hint(page)).toHaveCount(0)
        await expect(start).toBeFocused()
        await expect(page).toHaveURL(address)
        expect(await remembered()).toBe(before)
      })

      test('says that the source failed, asks again on Retry and can be ended', async ({ page, baseURL }) => {
        test.slow(tool === 'query')
        const broken = { source: true }
        await open(page, baseURL!, path, broken)
        await page.getByTestId('tour-start').click()
        const failure = page.getByTestId('tour-failure')
        for (let at = 1; at <= steps.length; at++) {
          await expect(hint(page)).toContainText(`Step ${at} of ${steps.length}`)
          await expect(failure.or(next(page).and(page.locator(':not([aria-disabled])'))).first()).toBeVisible(SLOW)
          if (await failure.isVisible())
            break
          await next(page).click()
        }
        await expect(failure).toBeVisible(SLOW)
        await expect(next(page)).toHaveAttribute('aria-disabled', 'true')
        broken.source = false
        await page.getByTestId('tour-retry').click()
        await expect(failure).toHaveCount(0, SLOW)
        await expect(next(page)).not.toHaveAttribute('aria-disabled', 'true', SLOW)
        await page.keyboard.press('Escape')
        await expect(hint(page)).toHaveCount(0)
      })
    })
  }
}

test.describe('the reader\'s own', () => {
  test.use({ viewport: sizes.desktop })

  test('query is there again, with its text', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/query')
    await page.locator('.cm-content').click()
    await page.keyboard.press('ControlOrMeta+a')
    await page.keyboard.insertText('SELECT 1')
    await page.getByTestId('tour-start').click()
    await step(page, 1, 5, en.tour.query.example.title)
    await expect(page.locator('.cm-content')).toContainText('Hamburg-Fuhlsbüttel')
    await page.getByTestId('tour-end').click()
    await expect(page.locator('.cm-content')).toHaveText('SELECT 1')
  })

  test('point of the heavy rainfall is there again', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/kostra?lat=50.7313&lon=13.7516')
    const point = page.getByTestId('kostra-point')
    const own = await point.textContent()
    await page.getByTestId('tour-start').click()
    await step(page, 1, 4, en.tour.kostra.point.title)
    await expect(point).toContainText('52.5200')
    await page.getByTestId('tour-end').click()
    await expect(point).toHaveText(own!)
    await expect(page).toHaveURL(/lat=50\.7313/)
  })
})

test.describe('around the tour', () => {
  test.use({ viewport: sizes.desktop })

  test('Escape closes the tooltip of the Query chart first', async ({ page, baseURL }) => {
    test.slow()
    await open(page, baseURL!, '/query')
    await page.getByTestId('tour-start').click()
    for (let at = 1; at <= 3; at++) {
      await step(page, at, 5, en.tour.query[TOURS[0].steps[at - 1]!].title)
      await next(page).click()
    }
    await step(page, 4, 5, en.tour.query.result.title)
    await page.getByRole('tab', { name: en.queryPage.view.chart }).click()
    const stage = page.getByTestId('query-chart-stage')
    const tip = stage.locator('.qc-tip')
    await expect(async () => {
      await stage.hover({ position: { x: 200 + Math.random() * 100, y: 150 } })
      await expect(tip).toBeVisible({ timeout: 1000 })
    }).toPass()
    await page.keyboard.press('Escape')
    await expect(tip).toBeHidden()
    await expect(hint(page)).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(hint(page)).toHaveCount(0)
  })

  test('a database that does not start is started anew on Retry', async ({ page, baseURL }) => {
    test.slow()
    let stalled = true
    await page.route(/\.wasm(\?|$)/, route => stalled ? undefined : route.fallback())
    await open(page, baseURL!, '/query')
    await page.getByTestId('tour-start').click()
    for (let at = 1; at <= 3; at++) {
      await step(page, at, 5, en.tour.query[TOURS[0].steps[at - 1]!].title)
      await next(page).click()
    }
    const retry = page.getByTestId('tour-retry')
    await expect(retry).toBeVisible(SLOW)
    stalled = false
    // the first Retry waits on: a slow download is not begun again. Offered anew after that, it starts another database
    await retry.click()
    await expect(retry).toBeVisible(SLOW)
    await retry.click()
    await expect(next(page)).not.toHaveAttribute('aria-disabled', 'true', SLOW)
  })

  test('the map\'s tour says that the panel is below on a tablet held upright', async ({ page, baseURL }) => {
    await page.setViewportSize({ width: 820, height: 1180 })
    await open(page, baseURL!, '/map')
    await page.getByTestId('tour-start').click()
    await step(page, 1, 4, en.tour.map.layers.title)
    await next(page).click()
    await expect(hint(page)).toContainText(en.tour.map.station.textBelow)
  })

  test('a link to the map itself ends the map\'s tour', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/map')
    await page.getByTestId('tour-start').click()
    await step(page, 1, 4, en.tour.map.layers.title)
    // what a station picked in the header's search does
    await page.evaluate(() => (document.querySelector('#__nuxt') as any).__vue_app__.config.globalProperties.$router.push('/map?layer=measured&station=03987'))
    await expect(hint(page)).toHaveCount(0)
    await expect(page.getByTestId('map-station-name')).toHaveText('Potsdam')
  })
})
