import type { Page } from '@playwright/test'
import type { ExampleTool } from '../../app/utils/examples'
import type { Station } from '../../shared/types/api'
import { readFileSync } from 'node:fs'
import { expect, test } from '@playwright/test'
import { EXAMPLES } from '../../app/utils/examples'
import { defaultHandlers, mockBackend } from './accessibility/mock-backend'
import { gotoWaitsForHydration } from './hydration'

// "Try an example" (GH-4789): every example, pressed on the bare page of its tool, gives its result from the mocked backend. The focus goes with it,
// and on a phone the page does too.

gotoWaitsForHydration(test)
test.use({ locale: 'en-US' })

const en = JSON.parse(readFileSync(new URL('../../i18n/locales/en.json', import.meta.url), 'utf8'))

const PAGES: Record<ExampleTool, string> = { forecast: '/meteogram', explorer: '/explorer', stripes: '/stripes', climate: '/climate', compare: '/compare', kostra: '/kostra' }

/** What shows that the result is there */
const RESULTS: Record<ExampleTool, (page: Page) => ReturnType<Page['locator']>> = {
  forecast: page => page.locator('h2[data-example-result]'),
  explorer: page => page.locator('.xc-canvas[data-drawn="true"] svg').first(),
  stripes: page => page.locator('.sc-canvas[data-drawn="true"] svg').first(),
  climate: page => page.getByTestId('climate-result').getByRole('img'),
  compare: page => page.getByTestId('compare-table'),
  kostra: page => page.getByTestId('kostra-table'),
}

const station = (id: string, name: string): Station => ({ station_id: id, name, region: null, latitude: 50, longitude: 10, elevation: 100, start_timestamp: '1900-01-01T00:00:00+00:00', end_timestamp: new Date(Date.now() - 2 * 86_400_000).toISOString() })
/** The stations the examples name, which the mock's own lists have not */
const OBSERVED = [station('02290', 'Hohenpeißenberg'), station('00403', 'Berlin-Dahlem (FU)'), station('01420', 'Frankfurt/Main'), station('01975', 'Hamburg-Fuhlsbüttel'), station('03379', 'München-Stadt'), station('03987', 'Potsdam'), station('05792', 'Zugspitze')]
const FORECAST = [station('10147', 'HAMBURG-FUHLSBUETTEL'), station('10384', 'BERLIN-TEMPELHOF'), station('10961', 'ZUGSPITZE')]

/** The monthly and yearly climate summary the Explorer's examples name, which the mock's coverage has not */
const summary = (...names: string[]) => ({ description: null, datasets: { climate_summary: { description: null, parameters: names.map(name => ({ name, name_original: name, unit_type: 'temperature', unit: 'degree_celsius', description: name, aggregation: null })) } } })
const COVERAGE = { monthly: summary('precipitation_amount'), annual: summary('temperature_air_mean_2m', 'sunshine_duration') }

async function backend(page: Page, baseURL: string) {
  const usual = defaultHandlers()
  const listed = (list: Station[], url: URL) => {
    const wanted = url.searchParams.getAll('stations').flatMap(ids => ids.split(','))
    return { stations: wanted.length ? list.filter(entry => wanted.includes(entry.station_id)) : list }
  }
  return mockBackend(page, baseURL, {
    'stations': (url, route) => url.searchParams.get('network') === 'mosmix' && url.searchParams.get('parameters') !== 'hourly/snow'
      ? listed(FORECAST, url)
      : url.searchParams.get('network') === 'observation' && !url.searchParams.has('rank') ? listed(OBSERVED, url) : usual.stations!(url, route),
    'coverage': () => ({ metadata: { api_version: '1', schema_version: '1', warnings: [] }, resolutions: COVERAGE }),
    'stripes/stations': () => ({ stations: OBSERVED }),
    'compare/stations': () => ({ stations: OBSERVED }),
    // the made-up annual record of the mock's first station, whatever station is asked for
    'stripes/values': (url, route) => {
      const first = new URL(url)
      first.searchParams.set('stations', '00011')
      return usual['stripes/values']!(first, route)
    },
  })
}

const all = (Object.keys(EXAMPLES) as ExampleTool[]).flatMap(tool => EXAMPLES[tool].map(example => ({ tool, ...example, label: en.toolExamples[tool][example.key] as string })))

/** Whether the top of what an example shows is on the screen, below the header, with more than a sliver under it; for the Explorer, of its chart */
function seen(page: Page, tool: ExampleTool) {
  return page.locator(tool === 'explorer' ? '[data-example-view]' : '[data-example-result]').first().evaluate((element) => {
    const { top } = element.getBoundingClientRect()
    return top > 55 && window.innerHeight - top > window.innerHeight / 4
  })
}

async function press(page: Page, tool: ExampleTool, label: string) {
  await page.goto(PAGES[tool])
  await page.getByTestId('tool-examples').getByRole('link', { name: label, exact: true }).click()
}

test.describe('an example on a wide window', () => {
  test.use({ viewport: { width: 1280, height: 900 } })

  for (const { tool, label } of all) {
    test(`${tool}: ${label}`, async ({ page, baseURL }) => {
      await backend(page, baseURL!)
      await press(page, tool, label)
      await expect(RESULTS[tool](page)).toBeVisible()
      await expect(page.getByTestId('tool-examples')).toHaveCount(0)
      // the link is gone: the focus is on the result, not on the body
      await expect(page.locator('[data-example-result]').first()).toBeFocused()
      // in sight, whether it was there already or the page went to it
      await expect.poll(() => seen(page, tool)).toBe(true)
      // a result that is in view as the page stands does not move it
      if (tool === 'forecast' || tool === 'stripes' || tool === 'climate' || tool === 'compare')
        expect(await page.evaluate(() => window.scrollY)).toBe(0)
      // and the map of the heavy rainfall goes to the point, which is near enough to see its cell
      if (tool === 'kostra')
        await expect.poll(() => page.locator('.leaflet-tile').evaluateAll(tiles => Math.max(0, ...tiles.map(tile => Number(/\/(\d+)\/\d+\/\d+\.png/.exec((tile as HTMLImageElement).src)?.[1] ?? 0))))).toBeGreaterThanOrEqual(9)
    })
  }
})

// both cases of the rule: a window that holds every result, and one too short for those that stand below the choice
for (const { height, moves, tools } of [
  { height: 2600, moves: false, tools: Object.keys(EXAMPLES) as ExampleTool[] },
  { height: 420, moves: true, tools: ['explorer', 'climate', 'kostra'] as ExampleTool[] },
]) {
  test.describe(`an example on a wide window of ${height} pixels`, () => {
    test.use({ viewport: { width: 1280, height } })

    for (const tool of tools) {
      test(`${tool}: ${moves ? 'the page goes to the result' : 'the page stays, the result being in sight'}`, async ({ page, baseURL }) => {
        await page.emulateMedia({ reducedMotion: 'reduce' })
        await backend(page, baseURL!)
        await press(page, tool, en.toolExamples[tool][EXAMPLES[tool][0]!.key])
        await expect(RESULTS[tool](page)).toBeVisible()
        await expect(page.locator('[data-example-result]').first()).toBeFocused()
        if (moves)
          await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(0)
        else
          expect(await page.evaluate(() => window.scrollY)).toBe(0)
      })
    }
  })
}

test.describe('an example on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 } })

  for (const tool of Object.keys(EXAMPLES) as ExampleTool[]) {
    test(`${tool}: the page goes to the result`, async ({ page, baseURL }) => {
      await page.emulateMedia({ reducedMotion: 'reduce' })
      await backend(page, baseURL!)
      await press(page, tool, en.toolExamples[tool][EXAMPLES[tool][0]!.key])
      await expect(RESULTS[tool](page)).toBeVisible()
      const result = page.locator('[data-example-result]').first()
      await expect(result).toBeFocused()
      // below the sticky header, or as far as the page goes
      // for the Explorer, its chart
      await expect.poll(() => (tool === 'explorer' ? page.locator('[data-example-view]') : result).evaluate((element) => {
        const top = element.getBoundingClientRect().top
        const atEnd = window.scrollY >= document.documentElement.scrollHeight - window.innerHeight - 2
        return window.scrollY > 0 && top >= 0 && (top < 200 || atEnd)
      })).toBe(true)
    })
  }

  test('a link that was not pressed does not move the page', async ({ page, baseURL }) => {
    await backend(page, baseURL!)
    await page.goto('/climate?station=01975')
    await expect(RESULTS.climate(page)).toBeVisible()
    expect(await page.evaluate(() => window.scrollY)).toBe(0)
  })

  test('a key pressed while the result loads keeps the page where it is, and the focus still goes to the result', async ({ page, baseURL }) => {
    const mock = await backend(page, baseURL!)
    const answer = mock.handlers.statistics!
    let release!: () => void
    const held = new Promise<void>((resolve) => {
      release = resolve
    })
    mock.handlers.statistics = async (url, route) => {
      await held
      return answer(url, route)
    }
    // a smooth scroll already under way would still be moving when the position is read
    await page.emulateMedia({ reducedMotion: 'reduce' })
    await press(page, 'climate', en.toolExamples.climate.hamburg)
    await expect(page.locator('[data-example-result]')).toBeFocused()
    await page.keyboard.press('Shift')
    const before = await page.evaluate(() => window.scrollY)
    release()
    await expect(page.getByRole('heading', { name: /Climate chart/ })).toBeFocused()
    expect(await page.evaluate(() => window.scrollY)).toBe(before)
  })

  test('a click elsewhere while the result loads leaves the focus where the reader put it', async ({ page, baseURL }) => {
    const mock = await backend(page, baseURL!)
    const answer = mock.handlers.statistics!
    let release!: () => void
    const held = new Promise<void>((resolve) => {
      release = resolve
    })
    mock.handlers.statistics = async (url, route) => {
      await held
      return answer(url, route)
    }
    await press(page, 'climate', en.toolExamples.climate.hamburg)
    await expect(page.locator('[data-example-result]')).toBeFocused()
    await page.locator('h1').click()
    release()
    await expect(page.getByRole('heading', { name: /Climate chart/ })).toBeVisible()
    await expect(page.locator('[data-example-result]').first()).not.toBeFocused()
  })

  test('a step back and forward is no press: the page is not moved to the result again', async ({ page, baseURL }) => {
    await backend(page, baseURL!)
    await press(page, 'climate', en.toolExamples.climate.hamburg)
    await expect(page.getByRole('heading', { name: /Climate chart/ })).toBeFocused()
    await page.goBack()
    await expect(page.getByRole('link', { name: en.toolExamples.climate.hamburg })).toBeVisible()
    await page.goForward()
    await expect(page.getByRole('heading', { name: /Climate chart/ })).toBeVisible()
    await expect(page.getByRole('heading', { name: /Climate chart/ })).not.toBeFocused()
  })

  test('once the result is at the top, a page that grows does not take the reader back to it', async ({ page, baseURL }) => {
    await backend(page, baseURL!)
    await page.emulateMedia({ reducedMotion: 'reduce' })
    await press(page, 'forecast', en.toolExamples.forecast.berlin)
    const heading = page.locator('h2[data-example-result]')
    await expect.poll(async () => (await heading.boundingBox())!.y).toBeLessThan(80)
    // as a tap on the status bar of a phone does, which is a scroll and nothing else
    await page.evaluate(() => window.scrollTo(0, 0))
    // and as a panel that loads late does
    await page.evaluate(() => document.getElementById('content')!.append(Object.assign(document.createElement('div'), { style: 'height: 400px' })))
    await page.waitForTimeout(300)
    expect(await page.evaluate(() => window.scrollY)).toBe(0)
  })

  test('fits 320 px without a sideways scroll', async ({ page, baseURL }) => {
    await page.setViewportSize({ width: 320, height: 700 })
    await backend(page, baseURL!)
    for (const path of Object.values(PAGES)) {
      await page.goto(path)
      await expect(page.getByTestId('tool-examples')).toBeVisible()
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320)
    }
  })
})

test('a year typed while the list of the stripes loads leaves the example to Show', async ({ page, baseURL }) => {
  const mock = await backend(page, baseURL!)
  const answer = mock.handlers['stripes/stations']!
  let release!: () => void
  const held = new Promise<void>((resolve) => {
    release = resolve
  })
  mock.handlers['stripes/stations'] = async (url, route) => {
    await held
    return answer(url, route)
  }
  await press(page, 'stripes', en.toolExamples.stripes.hohenpeissenberg)
  await expect(page).toHaveURL(/station=02290/)
  await page.getByLabel(en.stripes.startYear).fill('1950')
  release()
  await expect(page.getByRole('button', { name: 'Show', exact: true })).toBeEnabled()
  await expect(page.getByTestId('tool-placeholder')).toBeVisible()
})

test('an address with a slash at its end still arrives at the result', async ({ page, baseURL }) => {
  await backend(page, baseURL!)
  await page.goto('/climate/')
  await page.getByTestId('tool-examples').getByRole('link', { name: en.toolExamples.climate.hamburg, exact: true }).click()
  await expect(page.getByRole('heading', { name: /Climate chart/ })).toBeFocused()
})

test('a link that is opened rather than pressed fills the tool and waits for Show', async ({ page, baseURL }) => {
  await backend(page, baseURL!)
  await page.goto(EXAMPLES.stripes[0]!.to)
  await expect(page.getByRole('button', { name: 'Show', exact: true })).toBeEnabled()
  await expect(page.getByTestId('tool-placeholder')).toBeVisible()
})
