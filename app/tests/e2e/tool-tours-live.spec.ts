import type { Page } from '@playwright/test'
import type { Handlers } from './accessibility/mock-backend'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'
import { climateStatisticsAnswer } from '../helpers/climate-answer'
import { radarAnswer } from '../helpers/radar-answer'
import { ApiFailure, defaultHandlers, mockBackend } from './accessibility/mock-backend'
import { gotoWaitsForHydration } from './hydration'

// The guided tours of the Climate stripes, the Forecast, the Radar (GH-5035) and the climate of a place (GH-4791), on a desktop's window and a phone's, with
// the API answered by the mock backend. What the tours share is `explorer-tour.spec.ts`'s.

gotoWaitsForHydration(test)

const en = JSON.parse(readFileSync(fileURLToPath(new URL('../../i18n/locales/en.json', import.meta.url)), 'utf-8'))

const sizes = { desktop: { width: 1280, height: 900 }, phone: { width: 390, height: 780 } }

const HOHENPEISSENBERG = { station_id: '02290', name: 'Hohenpeißenberg', region: 'Bayern', latitude: 47.8009, longitude: 11.0108, elevation: 977, start_timestamp: '1781-01-01T00:00:00+00:00', end_timestamp: '2025-12-31T00:00:00+00:00' }
const HAMBURG = { station_id: '01975', name: 'Hamburg-Fuhlsbüttel', region: 'Hamburg', latitude: 53.6332, longitude: 9.9881, elevation: 11, start_timestamp: '1936-01-01T00:00:00+00:00', end_timestamp: '2026-12-31T00:00:00+00:00' }
const FUHLSBUETTEL = { station_id: '10147', name: 'HAMBURG-FU.', region: null, latitude: 53.63, longitude: 10, elevation: 16, start_timestamp: null, end_timestamp: null }

async function open(page: Page, baseURL: string, path: string, broken: { source: boolean } = { source: false }, extra: Handlers = {}) {
  await page.context().addCookies([{ name: 'wd_lang_pick', value: 'en', url: baseURL }])
  const now = new Date()
  const defaults = defaultHandlers(now)
  const down = () => new ApiFailure(500, 'The source did not answer')
  const handlers: Handlers = {
    'stations': (url, route) => url.searchParams.get('network') === 'mosmix'
      ? { stations: [FUHLSBUETTEL] }
      // the station of the climate tour's example
      : url.searchParams.get('stations') === '01975' || url.searchParams.get('parameters') === 'daily/climate_summary/temperature_air_mean_2m' ? { stations: [HAMBURG] } : defaults.stations!(url, route),
    'statistics': url => broken.source
      ? down()
      : climateStatisticsAnswer({ stations: url.searchParams.get('stations'), parameters: url.searchParams.get('parameters'), aggregate: url.searchParams.get('aggregate') }),
    'values': async (url, route) => {
      if (url.searchParams.get('network') !== 'mosmix')
        return defaults.values!(url, route)
      if (broken.source)
        return down()
      // the run of the forecast, issued three hours ago
      const answer = await defaults.values!(url, route) as { values: unknown, metadata?: object }
      return { ...answer, metadata: { ...answer.metadata, data_updated_at: new Date(now.getTime() - 3 * 3_600_000).toISOString() } }
    },
    'stripes/stations': () => ({ stations: [HOHENPEISSENBERG] }),
    'stripes/values': (url, route) => broken.source ? down() : defaults['stripes/values']!(url, route),
    'radar/frames': (url, route) => broken.source ? down() : defaults['radar/frames']!(url, route),
    ...extra,
  }
  await mockBackend(page, baseURL, handlers)
  await page.goto(path)
}

const hint = (page: Page) => page.getByTestId('tour-hint')
const next = (page: Page) => page.getByTestId('tour-next')

const SLOW = { timeout: 30_000 }

async function step(page: Page, at: number, total: number, title: string) {
  await expect(hint(page)).toContainText(`Step ${at} of ${total}`)
  await expect(hint(page).getByRole('heading', { name: title })).toBeVisible()
  await expect(next(page)).not.toHaveAttribute('aria-disabled', 'true', SLOW)
}

const TOURS = [
  { tool: 'stripes', path: '/stripes', failsAt: 2, steps: ['station', 'colours', 'years', 'take'] },
  { tool: 'forecast', path: '/meteogram', failsAt: 1, steps: ['place', 'curves', 'run'] },
  { tool: 'radar', path: '/radar', failsAt: 1, steps: ['play', 'forecast', 'legend', 'position'] },
  { tool: 'climate', path: '/climate', failsAt: 2, steps: ['station', 'chart', 'days', 'records', 'share'] },
] as const

/** What the reader finds in the marked area of the step, by its number */
const MARKED: Record<string, Record<number, (page: Page) => Promise<void>>> = {
  stripes: {
    3: async page => expect(page.locator('[data-tour="stripes-years"] input').first()).toHaveValue('1781'),
    4: async page => expect(page.locator('[data-tour="stripes-take"]')).toBeInViewport(),
  },
  forecast: {
    2: async (page) => {
      await expect(page.locator('[data-tour="forecast-chart"] :is(svg, canvas)').first()).toBeVisible()
      // a phone's chart is wider than its strip, as the hint says
      const phone = page.viewportSize()!.width < 768
      if (!phone)
        return expect(hint(page)).not.toContainText(en.tour.forecast.curves.swipe)
      await expect(hint(page)).toContainText(en.tour.forecast.curves.swipe)
      expect(await page.locator('[data-tour="forecast-chart"]').evaluate(el => [el, ...el.querySelectorAll('*')].some(child => child.scrollWidth > child.clientWidth + 100 && ['auto', 'scroll'].includes(getComputedStyle(child).overflowX)))).toBe(true)
    },
    3: async (page) => {
      await expect(hint(page)).toContainText('This one was issued on')
      await expect(hint(page)).toContainText(en.tour.forecast.run.earlier)
    },
  },
  climate: {
    1: async page => expect(page.locator('[data-tour="climate-station"]')).toContainText('Hamburg-Fuhlsbüttel'),
    2: async page => expect(page.locator('[data-tour="climate-chart"]')).toBeInViewport(),
    3: async page => expect(page.locator('[data-tour="climate-days"]')).toBeInViewport(),
    4: async page => expect(page.getByTestId('climate-records-warmestYears')).toBeInViewport(),
    5: async page => expect(page.getByTestId('share-button')).toBeInViewport(),
  },
  radar: {
    2: async (page) => {
      await expect(page.getByTestId('radar-play')).toHaveAttribute('aria-label', en.radar.pause)
      await expect(hint(page)).toContainText('hatched end')
    },
    4: async page => expect(page.getByTestId('use-my-location-button')).toBeInViewport(),
  },
}

for (const [device, viewport] of Object.entries(sizes)) {
  for (const { tool, path, failsAt, steps } of TOURS) {
    test.describe(`the tour of ${tool} on a ${device}`, () => {
      test.use({ viewport })

      test('leads through its steps and gives the page back', async ({ page, baseURL }) => {
        // the position is asked for by the reader's press alone, which no tour makes
        await page.addInitScript(() => {
          (window as any).__asked = 0
          navigator.geolocation.getCurrentPosition = () => {
            (window as any).__asked++
          }
        })
        await open(page, baseURL!, path)
        const start = page.getByTestId('tour-start')
        await expect(start).toHaveCount(1)
        const address = page.url()
        const remembered = () => page.evaluate(() => JSON.stringify(Object.entries(window.localStorage).filter(([key]) => key !== 'nuxt-color-mode').sort()))
        const before = await remembered()
        // (chunks are named by their hash, save for the style of the shared part, which comes with any tour: not even as a prefetch)
        await expect(page.locator('link[href*="ToolTour"]')).toHaveCount(0)
        await start.click()
        // and that style is in the page then, so that the line above says something
        await expect(page.locator('link[rel="stylesheet"][href*="ToolTour"]')).not.toHaveCount(0)
        for (const [at, key] of steps.entries()) {
          await step(page, at + 1, steps.length, en.tour[tool][key].title)
          await expect(hint(page)).toBeFocused()
          await expect(page.getByTestId('tour-ring')).toBeVisible()
          await MARKED[tool]![at + 1]?.(page)
          await next(page).click()
        }
        await expect(hint(page)).toHaveCount(0)
        await expect(start).toBeFocused()
        await expect(page).toHaveURL(address)
        expect(await remembered()).toBe(before)
        expect(await page.evaluate(() => (window as any).__asked)).toBe(0)
      })

      test('says that the source failed, asks again on Retry and can be ended', async ({ page, baseURL }) => {
        const broken = { source: true }
        await open(page, baseURL!, path, broken)
        await page.getByTestId('tour-start').click()
        const failure = page.getByTestId('tour-failure')
        // the steps before the one that needs what is missing, which Next does not leave
        for (let at = 1; at < failsAt; at++) {
          await expect(hint(page)).toContainText(`Step ${at} of ${steps.length}`)
          await expect(next(page)).not.toHaveAttribute('aria-disabled', 'true', SLOW)
          await next(page).click()
        }
        await expect(hint(page)).toContainText(`Step ${failsAt} of ${steps.length}`)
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

test.describe('live data', () => {
  test.use({ viewport: sizes.desktop })

  test('a radar with no forecast is told as that', async ({ page, baseURL }) => {
    const answer = radarAnswer({ now: Date.now() })
    await open(page, baseURL!, '/radar', undefined, {
      'radar/frames': () => ({ ...answer, frames: answer.frames.filter(frame => frame.kind === 'observation') }),
    })
    await page.getByTestId('tour-start').click()
    await step(page, 1, 4, en.tour.radar.play.title)
    await next(page).click()
    await expect(hint(page)).toContainText(en.tour.radar.forecast.none)
  })

  test('a forecast without its list of runs speaks of no earlier run', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/meteogram', undefined, { issues: () => new ApiFailure(500, 'down') })
    await page.getByTestId('tour-start').click()
    await step(page, 1, 3, en.tour.forecast.place.title)
    await next(page).click()
    await step(page, 2, 3, en.tour.forecast.curves.title)
    await next(page).click()
    await step(page, 3, 3, en.tour.forecast.run.title)
    await expect(hint(page)).toContainText(en.tour.forecast.run.cycle)
    await expect(hint(page)).not.toContainText(en.tour.forecast.run.earlier)
  })

  test('a radar list that is empty is told, and asked again by a new copy', async ({ page, baseURL }) => {
    const none = { empty: true }
    const answer = radarAnswer({ now: Date.now() })
    await open(page, baseURL!, '/radar', undefined, { 'radar/frames': () => none.empty ? { ...answer, frames: [] } : answer })
    await page.getByTestId('tour-start').click()
    await expect(page.getByTestId('tour-failure')).toContainText(en.radar.empty, SLOW)
    none.empty = false
    await page.getByTestId('tour-retry').click()
    await step(page, 1, 4, en.tour.radar.play.title)
  })
})

test.describe('the reader\'s own', () => {
  test.use({ viewport: sizes.desktop })

  test('forecast station is there again', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/meteogram?station=10147&view=table')
    await expect(page.getByRole('table').first()).toBeVisible(SLOW)
    const address = page.url()
    await page.getByTestId('tour-start').click()
    await step(page, 1, 3, en.tour.forecast.place.title)
    await expect(page.locator('[data-tour="forecast-chart"]')).toBeVisible()
    await page.getByTestId('tour-end').click()
    await expect(page.getByRole('table').first()).toBeVisible()
    await expect(page).toHaveURL(address)
  })
})

test.describe('on a phone', () => {
  test.use({ viewport: sizes.phone })

  test('keeps the Forecast\'s tour when Escape closes the chart\'s readout', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/meteogram')
    await page.getByTestId('tour-start').click()
    await expect(next(page)).not.toHaveAttribute('aria-disabled', 'true', SLOW)
    await next(page).click()
    await expect(hint(page)).toContainText('Step 2 of 3')
    const readout = page.getByTestId('meteogram-readout')
    await expect(async () => {
      await page.locator('[data-tour="forecast-chart"] .mg-canvas').first().hover({ position: { x: 200, y: 150 } })
      await expect(readout).toBeVisible({ timeout: 1000 })
    }).toPass()
    await page.keyboard.press('Escape')
    await expect(readout).toHaveCount(0)
    await expect(hint(page)).toContainText('Step 2 of 3')
    await page.keyboard.press('Escape')
    await expect(hint(page)).toHaveCount(0)
  })

  test('keeps the Climate stripes\' tour when Escape closes a year\'s readout', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/stripes')
    await page.getByTestId('tour-start').click()
    await next(page).click()
    await expect(hint(page)).toContainText('Step 2 of 4')
    await expect(next(page)).not.toHaveAttribute('aria-disabled', 'true', SLOW)
    const readout = page.getByTestId('stripes-readout')
    await page.locator('[data-tour="stripes-chart"] .sc-stage').focus()
    await page.keyboard.press('ArrowRight')
    await expect(readout).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(readout).toHaveCount(0)
    await expect(hint(page)).toContainText('Step 2 of 4')
  })

  test('leaves the reader\'s radar map at its view when the tour is started before the map is in', async ({ page, baseURL }) => {
    // the map's code arrives after the tour's
    let release = () => {}
    const held = new Promise<void>(resolve => (release = resolve))
    // chunks are named by their hash: the map's is known by a class of its own
    await page.route(/\/_nuxt\/[^/]+\.js$/, async (route) => {
      const response = await route.fetch()
      if ((await response.text()).includes('station-map-over-group'))
        await held
      await route.fulfill({ response })
    })
    await open(page, baseURL!, '/radar')
    await page.getByTestId('tour-start').click()
    await expect(hint(page)).toBeVisible(SLOW)
    release()
    await page.waitForTimeout(1500)
    await page.keyboard.press('Escape')
    await expect(hint(page)).toHaveCount(0)
    // Germany fills the map: the zoom is far from the world's, which is 2
    await expect.poll(async () => page.locator('.leaflet-tile').evaluateAll(tiles => Math.max(...tiles.map(tile => Number(/\/(\d+)\/\d+\/\d+\.png/.exec((tile as HTMLImageElement).src)?.[1] ?? 0))))).toBeGreaterThanOrEqual(4)
  })

  test('keeps the position asked for before the radar map is in', async ({ page, context, baseURL }) => {
    await context.grantPermissions(['geolocation'])
    await context.setGeolocation({ latitude: 53.55, longitude: 10 })
    let release = () => {}
    const held = new Promise<void>(resolve => (release = resolve))
    await page.route(/\/_nuxt\/[^/]+\.js$/, async (route) => {
      const response = await route.fetch()
      if ((await response.text()).includes('station-map-over-group'))
        await held
      await route.fulfill({ response })
    })
    await open(page, baseURL!, '/radar')
    // the line of the frames' loading goes once they are in and moves the button up: a press held while it does is lost (GH-5306)
    await expect(page.getByText(en.radar.framesReady)).toBeAttached()
    await page.getByTestId('use-my-location-button').click()
    await page.waitForTimeout(500)
    await page.getByTestId('tour-start').click()
    await expect(hint(page)).toBeVisible(SLOW)
    release()
    await page.waitForTimeout(1500)
    await page.keyboard.press('Escape')
    await expect(hint(page)).toHaveCount(0)
    // close on the reader, not all of Germany
    await expect.poll(async () => page.locator('.leaflet-tile').evaluateAll(tiles => Math.max(...tiles.map(tile => Number(/\/(\d+)\/\d+\/\d+\.png/.exec((tile as HTMLImageElement).src)?.[1] ?? 0))))).toBeGreaterThanOrEqual(9)
  })

  test('has the radar\'s two chips apart', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/de-hh/radar')
    await page.getByTestId('radar-step-forward').click()
    const chip = (await page.getByTestId('radar-chip').boundingBox())!
    const button = (await page.getByTestId('tour-start').boundingBox())!
    expect(button.x >= chip.x + chip.width || button.y >= chip.y + chip.height).toBe(true)
  })

  test('has its button where it moves nothing down', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/meteogram')
    // in the empty area, under the station's card
    await expect(page.getByTestId('tool-placeholder').getByTestId('tour-start')).toBeVisible()
    // measured at the header's end: under it the bare page has its examples (GH-4789), which a chosen station takes away
    const bottom = () => page.locator('.page-header').evaluate(header => header.getBoundingClientRect().bottom + window.scrollY)
    const before = await bottom()
    await page.goto('/meteogram?station=10147')
    // with a station, a link at the end of the eyebrow's line
    const link = page.locator('.page-corner').getByTestId('tour-start')
    await expect(link).toBeVisible(SLOW)
    expect(await bottom()).toBe(before)
    // no row of actions, which empty would be a gap above the tool
    await expect(page.locator('.page-header > div > [data-print="hide"]')).toHaveCount(0)
  })

  test('has the climate page\'s button where a chosen station moves nothing down', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/climate')
    await expect(page.locator('.page-header').getByTestId('tour-start')).toBeVisible()
    // measured at the header's end, as above: the examples under it go with the choice
    const bottom = () => page.locator('.page-header').evaluate(header => header.getBoundingClientRect().bottom + window.scrollY)
    const before = await bottom()
    await page.goto('/climate?station=01975')
    await expect(page.locator('[data-tour="climate-station"]')).toContainText('Hamburg-Fuhlsbüttel', SLOW)
    await expect(page.locator('.page-header').getByTestId('tour-start')).toBeVisible()
    expect(await bottom()).toBe(before)
  })

  test('has a button there that lies over no other, in any language', async ({ page }) => {
    for (const locale of ['', '/de-hh', '/es', '/lb', '/fr']) {
      await page.goto(`${locale}/meteogram?station=10147`)
      const link = page.locator('.page-corner').getByTestId('tour-start')
      await expect(link).toBeVisible(SLOW)
      const box = (await link.boundingBox())!
      expect(box.height).toBeGreaterThanOrEqual(43)
      for (const other of [page.getByTestId('page-info'), page.locator('.page-title-row button').last(), page.locator('.page-eyebrow')]) {
        const its = (await other.boundingBox())!
        // the eyebrow's line is shared: its words end before the link begins
        const words = await other.evaluate((el) => {
          const range = document.createRange()
          range.selectNodeContents(el)
          return range.getBoundingClientRect().toJSON() as { x: number, y: number, width: number, height: number }
        })
        const area = (await other.getAttribute('class'))?.includes('page-eyebrow') ? words : its
        const apart = box.x >= area.x + area.width || area.x >= box.x + box.width || box.y >= area.y + area.height || area.y >= box.y + box.height
        expect(apart, `${locale || 'en'}: ${JSON.stringify([box, area])}`).toBe(true)
      }
    }
  })
})
