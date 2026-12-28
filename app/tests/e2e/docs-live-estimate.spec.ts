import type { Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'
import { ApiFailure, mockBackend } from './accessibility/mock-backend'
import { WCAG_TAGS } from './accessibility/scan'
import { gotoWaitsForHydration } from './hydration'

// The live example of interpolation and summary on the documentation's pages (GH-5175): it opens with a recorded answer and asks nothing, asks once
// the reader changes something, by keyboard and on a phone, and is read without a script. The backend is a mock, the map's tiles a pixel.

gotoWaitsForHydration(test)

const PAGE = '/docs/usage/interpolation'
const METHOD = '/docs/usage/interpolation/method'
const recorded = JSON.parse(readFileSync(fileURLToPath(new URL('../../app/data/live-estimate-example.json', import.meta.url)), 'utf-8'))

// real readings around Offenbach, which the recorded example names too (`scripts/record-live-compare.py`)
const comparison = JSON.parse(readFileSync(fileURLToPath(new URL('../fixtures/live-compare.json', import.meta.url)), 'utf-8'))[0]

/** The mock answers the recorded ones again, with every estimate 1 degree higher, so that an answer is told from the recorded one */
function backend(page: Page, baseURL: string, asked: string[], override = {}) {
  const raised = (mode: 'interpolation' | 'summary') => ({
    ...recorded[mode].estimate,
    values: recorded[mode].estimate.values.map((row: { value: number }) => ({ ...row, value: row.value + 1 })),
  })
  return mockBackend(page, baseURL, {
    interpolate: (url) => {
      asked.push(url.pathname)
      return raised('interpolation')
    },
    summarize: (url) => {
      asked.push(url.pathname)
      return raised('summary')
    },
    values: (url) => {
      asked.push(url.pathname)
      if (url.searchParams.has('with_metadata'))
        return comparison.answer
      return recorded[url.searchParams.has('rank') ? 'summary' : 'interpolation'].values
    },
    ...override,
  })
}

const example = (page: Page) => page.getByTestId('live-estimate')
const value = (page: Page) => page.getByTestId('live-estimate-value')
const settings = (page: Page) => page.getByTestId('live-estimate-settings')

/** Unfold the boxes, which are folded at first */
async function unfold(page: Page) {
  await settings(page).locator('summary').click()
  await expect(page.getByTestId('live-estimate-update')).toBeVisible()
}

async function open(page: Page, path: string) {
  await page.goto(path)
  await example(page).scrollIntoViewIfNeeded()
  await expect(page.locator('.live-estimate .leaflet-container')).toBeVisible()
  await expect(page.locator('.live-estimate-chartbox svg')).toBeVisible()
}

test('opens with the recorded example and asks nothing', async ({ page, baseURL }) => {
  const asked: string[] = []
  await backend(page, baseURL!, asked)
  await open(page, PAGE)
  await expect(value(page)).toHaveText('10.0 °C')
  await expect(page.locator('.live-estimate-neighbours')).toHaveCount(1)
  await expect(page.locator('.live-estimate .live-estimate-mark')).toHaveCount(4)
  // the stations with a part in the value, and the estimate, are bold in the table
  const table = page.getByTestId('live-estimate-table')
  for (const name of ['Kahl/Main', 'Estimate'])
    await expect(table.locator('tbody th', { hasText: name })).toHaveCSS('font-weight', '700')
  await expect(page.getByTestId('live-estimate-credit')).toContainText('Deutscher Wetterdienst')
  expect(asked).toEqual([])
})

test('the method page opens with the summary, which changes station', async ({ page, baseURL }) => {
  const asked: string[] = []
  await backend(page, baseURL!, asked)
  await open(page, METHOD)
  await expect(page.getByTestId('live-estimate-status')).toContainText('Summary')
  await expect(page.locator('.live-estimate-neighbours')).toHaveCount(0)
  await expect(page.getByTestId('live-estimate-table')).toContainText('Schaafheim-Schlierbach')
  expect(asked).toEqual([])
})

test('is used with the keyboard: the day shown, the latitude and the point from the map', async ({ page, baseURL }) => {
  const asked: string[] = []
  await backend(page, baseURL!, asked)
  await open(page, PAGE)

  const day = page.getByLabel(/Day shown/)
  await day.focus()
  await page.keyboard.press('ArrowRight')
  await expect(page.getByTestId('live-estimate-date')).toHaveText('2 Jan 2022')
  // the chart marks the day with a dashed line
  await expect(page.locator('.live-estimate-chartbox svg path[stroke-dasharray]')).not.toHaveCount(0)

  await settings(page).locator('summary').focus()
  await page.keyboard.press('Enter')
  await page.getByLabel('Latitude').fill('50.05')
  await page.keyboard.press('Enter')
  await expect(value(page)).toHaveText('9.0 °C')
  expect(asked).toEqual(['/api/interpolate', '/api/values'])

  // the map moves by its own keys, and a button takes its centre
  asked.length = 0
  await page.locator('.live-estimate .leaflet-container').focus()
  await page.keyboard.press('ArrowRight')
  await page.getByTestId('live-estimate-centre').focus()
  await page.keyboard.press('Enter')
  await expect(page.getByLabel('Longitude')).not.toHaveValue('8.9')
  await expect.poll(() => asked).toEqual(['/api/interpolate', '/api/values'])
})

test('picks a place by keyboard, moves the map there and marks it until the point is moved', async ({ page, baseURL }) => {
  const asked: string[] = []
  await backend(page, baseURL!, asked)
  await open(page, PAGE)
  const places = page.getByRole('group', { name: 'Places' })
  const marked = places.locator('button[aria-pressed="true"]')
  await expect(marked).toHaveText('Frankfurt')

  await places.getByRole('button', { name: 'Harz, 800 m' }).focus()
  await page.keyboard.press('Enter')
  await expect(value(page)).toHaveText('11.0 °C')
  await expect(marked).toHaveText('Harz, 800 m')
  await expect(page.getByTestId('live-estimate-status')).toContainText('51.8° N, 10.6° E, 800 m')

  await places.getByRole('button', { name: 'Frankfurt' }).focus()
  asked.length = 0
  await page.keyboard.press('Space')
  await expect(value(page)).toHaveText('10.0 °C')
  expect(asked).toEqual([])

  await unfold(page)
  await page.getByLabel('Latitude').fill('50.05')
  await expect(marked).toHaveText('Your own point')
})

test('marks a point of one\'s own after a click on the map and after its centre, and opens at the latitude by keyboard', async ({ page, baseURL }) => {
  await backend(page, baseURL!, [])
  await open(page, PAGE)
  const places = page.getByRole('group', { name: 'Places' })
  const marked = places.locator('button[aria-pressed="true"]')

  const map = page.locator('.live-estimate .leaflet-container')
  await expect(map).toHaveCSS('cursor', 'crosshair')
  await map.click({ position: { x: 40, y: 200 } })
  await expect(marked).toHaveText('Your own point')

  await places.getByRole('button', { name: 'Berlin' }).click()
  await expect(marked).toHaveText('Berlin')

  await places.getByRole('button', { name: 'Your own point' }).focus()
  await page.keyboard.press('Enter')
  await expect(page.getByLabel('Latitude')).toBeFocused()
  await expect(marked).toHaveText('Berlin')
  await map.focus()
  await page.keyboard.press('ArrowLeft')
  await page.getByTestId('live-estimate-centre').press('Enter')
  await expect(marked).toHaveText('Your own point')
})

test('keeps the slider on the day shown when an answer has a longer range', async ({ page, baseURL }) => {
  const within = (url: URL) => {
    const [first, last] = url.searchParams.get('timestamp')!.split('/')
    const answer = recorded.interpolation.estimate
    return { ...answer, values: answer.values.filter((row: { timestamp: string }) => row.timestamp.slice(0, 10) >= first! && row.timestamp.slice(0, 10) <= last!) }
  }
  await backend(page, baseURL!, [], { interpolate: within })
  await open(page, PAGE)
  await unfold(page)
  await page.getByLabel('First day').fill('2022-01-10')
  await page.getByLabel(/Last day/).fill('2022-01-12')
  await page.getByTestId('live-estimate-update').click()
  await expect(page.getByTestId('live-estimate-date')).toHaveText('10 Jan 2022')
  await page.getByLabel('First day').fill('2022-01-01')
  await page.getByLabel(/Last day/).fill('2022-01-31')
  await page.getByTestId('live-estimate-update').click()
  const day = page.getByLabel(/Day shown/)
  await expect(day).toHaveAttribute('max', '30')
  await expect(day).toHaveValue('9')
})

test('says that a request failed, and keeps the example', async ({ page, baseURL }) => {
  await backend(page, baseURL!, [], { interpolate: () => new ApiFailure(503, 'The server is busy.') })
  await open(page, PAGE)
  await unfold(page)
  await page.getByTestId('live-estimate-update').click()
  await expect(page.getByTestId('live-estimate-error')).toContainText('The server is busy.')
  await expect(page.getByRole('button', { name: 'Retry' })).toBeVisible()
  await expect(value(page)).toHaveText('10.0 °C')
})

for (const width of [320, 360]) {
  test(`on a phone ${width} px wide nothing is wider than the screen or its card, and the value is on it`, async ({ page, baseURL }) => {
    await page.setViewportSize({ width, height: 780 })
    await backend(page, baseURL!, [])
    await open(page, PAGE)
    // the result comes first: the map is on the first screen of the card, under the places and their hint
    const from = (selector: string) => example(page).evaluate((card, of) => card.querySelector(of)!.getBoundingClientRect().top - card.getBoundingClientRect().top, selector)
    expect(await from('.live-estimate-mapbox')).toBeLessThan(400)
    await unfold(page)
    const top = async (label: string | RegExp) => (await page.getByLabel(label).boundingBox())!.y
    expect(await top('Longitude')).toBe(await top('Latitude'))
    expect(await top(/Last day/)).toBe(await top('First day'))
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    const past = await example(page).evaluate((card) => {
      const right = card.getBoundingClientRect().right
      return [...card.querySelectorAll('input, select, button, table')].filter(element => element.getBoundingClientRect().right > right).map(element => element.outerHTML.slice(0, 80))
    })
    expect(past).toEqual([])
    const box = page.locator('.live-estimate-tablebox')
    expect(await box.evaluate(element => element.scrollWidth - element.clientWidth)).toBeLessThanOrEqual(0)
    // the value's column is on the screen, not beside it
    await value(page).scrollIntoViewIfNeeded()
    await expect(value(page)).toBeInViewport({ ratio: 1 })
  })
}

test('keeps the figures in place while it asks', async ({ page, baseURL }) => {
  await page.setViewportSize({ width: 360, height: 780 })
  let answer = () => {}
  const held = new Promise<void>(resolve => (answer = resolve))
  await backend(page, baseURL!, [], {
    interpolate: async () => {
      await held
      return recorded.interpolation.estimate
    },
  })
  await open(page, PAGE)
  await unfold(page)
  // within the card, so that no scroll of the page counts
  const top = () => example(page).evaluate(card => card.querySelector('.live-estimate-mapbox')!.getBoundingClientRect().top - card.getBoundingClientRect().top)
  const before = await top()
  await page.getByTestId('live-estimate-update').click()
  await expect(page.getByTestId('live-estimate-status')).toContainText('Asking')
  expect(await top()).toBeCloseTo(before, 1)
  answer()
  await expect(page.getByTestId('live-estimate-status')).not.toContainText('Asking')
  expect(await top()).toBeCloseTo(before, 1)
})

for (const mode of ['light', 'dark'] as const) {
  test(`breaks no rule of WCAG 2.2 AA in the ${mode} theme`, async ({ page, baseURL }) => {
    await page.addInitScript(scheme => localStorage.setItem('nuxt-color-mode', scheme), mode)
    await backend(page, baseURL!, [])
    await open(page, PAGE)
    await unfold(page)
    // not under the page's sticky header, where the zoom buttons would count as covered
    await page.locator('.live-estimate-mapbox').evaluate(element => element.scrollIntoView({ block: 'center' }))
    const found = await new AxeBuilder({ page }).include('[data-testid="live-estimate"]').withTags(WCAG_TAGS).exclude('.leaflet-control-attribution').analyze()
    expect(found.violations.map(violation => `${violation.id}: ${violation.nodes.map(node => node.target).join()}`)).toEqual([])
  })
}

test('is read as a table without a script, and in the served Markdown', async ({ browser, baseURL, request }) => {
  const context = await browser.newContext({ javaScriptEnabled: false })
  const page = await context.newPage()
  await page.goto(`${baseURL}${PAGE}`)
  await expect(page.getByTestId('live-estimate-table')).toContainText('Kahl/Main')
  await expect(value(page)).toHaveText('10.0 °C')
  await expect(settings(page)).toBeHidden()
  await expect(page.locator('.live-estimate-mapbox')).toBeHidden()
  await context.close()

  const markdown = await (await request.get(`${PAGE}.md`)).text()
  expect(markdown).toContain('| Kahl/Main | 9.8 km | 108 m | 10.2 °C | 25 % |')
  expect(markdown).not.toContain('live-estimate')
})

test('loads its map and chart only once it is scrolled to', async ({ page, baseURL, request }) => {
  await page.setViewportSize({ width: 1280, height: 600 })
  await backend(page, baseURL!, [])
  await page.goto(PAGE)
  await expect(page.getByTestId('live-estimate-table')).toBeAttached()
  await expect(page.locator('.live-estimate .leaflet-container, .live-estimate-chartbox svg')).toHaveCount(0)
  // nor does the server's page ask for their libraries ahead (a production build, as CI's, has such hints)
  const html = await (await request.get(PAGE)).text()
  for (const [, script] of html.matchAll(/<link[^>]*rel="(?:module)?(?:prefetch|preload)"[^>]*href="(\/_nuxt\/[^"]+\.js)"/g)) {
    const source = await (await request.get(script!)).text()
    expect(source.includes('leaflet-container') || source.includes('zrender'), script).toBe(false)
  }
  await example(page).locator('.live-estimate-mapbox').scrollIntoViewIfNeeded()
  await expect(page.locator('.live-estimate .leaflet-container')).toBeVisible()
})

test('says where the map or the chart could not be loaded, and keeps the table', async ({ page, baseURL }) => {
  await backend(page, baseURL!, [])
  await page.goto(PAGE)
  await expect(page.getByTestId('live-estimate-table')).toBeAttached()
  await page.waitForLoadState('networkidle')
  // as after a redeploy: the script files the page has not loaded yet are gone
  await page.route('**/_nuxt/**', route => route.abort())
  await page.locator('.live-estimate-mapbox').scrollIntoViewIfNeeded()
  await expect(example(page).getByText('could not be loaded')).toHaveCount(2)
  await expect(value(page)).toHaveText('10.0 °C')
})

test('hands the focus on when a Retry works', async ({ page, baseURL }) => {
  let failing = true
  await backend(page, baseURL!, [], { interpolate: () => failing ? new ApiFailure(503, 'The server is busy.') : recorded.interpolation.estimate })
  await open(page, PAGE)
  await unfold(page)
  await page.getByTestId('live-estimate-update').click()
  const retry = page.getByRole('button', { name: 'Retry' })
  await expect(retry).toBeVisible()
  failing = false
  await retry.focus()
  await page.keyboard.press('Enter')
  await expect(page.getByTestId('live-estimate-error')).toHaveCount(0)
  await expect(page.getByTestId('live-estimate-status')).toBeFocused()
})

test('keeps the page where the example itself could not be loaded', async ({ page, baseURL }) => {
  await backend(page, baseURL!, [])
  // as after a redeploy, for a reader who follows a link within the app: the example's chunk is gone, from before the page could fetch it ahead
  await page.route('**/_nuxt/**', async (route) => {
    // a cold dev server drops one of its many module requests now and then: that one goes through as it is
    const response = await route.fetch().catch(() => null)
    if (!response)
      return route.continue()
    return (await response.text()).includes('Live example of interpolation and summary') ? route.abort() : route.fulfill({ response })
  })
  await page.goto('/docs/usage')
  await page.locator(`[data-testid="docs-page"] a[href="${PAGE}"]`).first().click()
  // the page's own heading: the dev server's error overlay has one too
  await expect(page.getByTestId('docs-page').getByRole('heading', { level: 1 })).toContainText(/interpolation/i)
  await expect(page.getByText('The live example could not be loaded.')).toBeVisible()
})

test('closes the chart\'s tooltip at Escape, and the pointer can move onto it', async ({ page, baseURL }) => {
  await backend(page, baseURL!, [])
  await open(page, PAGE)
  const chart = page.locator('.live-estimate-chartbox')
  await chart.scrollIntoViewIfNeeded()
  // whether the chart took the last Escape for itself
  await page.evaluate(() => window.addEventListener('keydown', event => document.body.dataset.taken = String(event.defaultPrevented)))
  // with no tooltip shown, the key is left to whatever else it closes (the search, a menu)
  await page.keyboard.press('Escape')
  await expect(page.locator('body')).toHaveAttribute('data-taken', 'false')
  await chart.hover({ position: { x: 200, y: 100 } })
  const tip = page.locator('.live-estimate-tip')
  await expect(tip).toBeVisible()
  await tip.hover()
  await expect(tip).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(tip).toBeHidden()
  await expect(page.locator('body')).toHaveAttribute('data-taken', 'true')
})

test('leaves the map as the reader zoomed it when only the days change', async ({ page, baseURL }) => {
  await backend(page, baseURL!, [])
  await open(page, PAGE)
  const mark = page.locator('.live-estimate .live-estimate-mark').first()
  const at = async () => (await mark.getAttribute('style'))!
  const framed = await at()
  await page.locator('.live-estimate .leaflet-control-zoom-in').click()
  await expect.poll(at).not.toBe(framed)
  // Leaflet moves the marks once its zoom has ended
  await page.waitForTimeout(500)
  const zoomed = await at()
  await unfold(page)
  await page.getByLabel(/Last day/).fill('2022-01-20')
  await page.getByTestId('live-estimate-update').click()
  await expect(value(page)).toHaveText('11.0 °C')
  expect(await at()).toBe(zoomed)
})

test('compares a station by keyboard from the table, and goes back', async ({ page, baseURL }) => {
  const asked: string[] = []
  await backend(page, baseURL!, asked)
  await open(page, PAGE)

  await page.getByRole('button', { name: /^Offenbach-Wetterpark: compare/ }).focus()
  await page.keyboard.press('Enter')
  const status = page.getByTestId('live-estimate-status')
  await expect(status).toBeFocused()
  await expect(status).toContainText('at Offenbach-Wetterpark, measured and estimated without it')
  await expect(page.getByTestId('live-estimate-difference')).toContainText('off on average')
  expect(asked).toEqual(['/api/values'])
  // two lines in the chart: the measured and the estimated
  await expect(page.getByTestId('live-estimate-legend').locator('li')).toHaveText(['Measured at Offenbach-Wetterpark', 'Estimate without it'])

  await page.getByTestId('live-estimate-back').focus()
  await page.keyboard.press('Enter')
  await expect(status).toContainText('Recorded example.')
  await expect(value(page)).toHaveText('10.0 °C')
  expect(asked).toEqual(['/api/values'])
})

test('compares a station by a click on its mark, which sets no point', async ({ page, baseURL }) => {
  const asked: string[] = []
  await backend(page, baseURL!, asked)
  await open(page, PAGE)

  await page.locator('.live-estimate .live-estimate-mark[title^="Offenbach-Wetterpark"]').click()
  await expect(page.getByTestId('live-estimate-difference')).toContainText('off on average')
  expect(asked).toEqual(['/api/values'])

  // a second click on it, the largest mark now, sets no point beside it
  await page.locator('.live-estimate .live-estimate-mark[title^="Offenbach-Wetterpark"]').click()
  await expect(page.getByTestId('live-estimate-back')).toBeVisible()
  await expect(page.getByTestId('live-estimate-status')).not.toContainText('Asking')
  expect(asked).toEqual(['/api/values'])
})

for (const width of [320, 360]) {
  test(`a comparison on a phone ${width} px wide is no wider than the screen`, async ({ page, baseURL }) => {
    await page.setViewportSize({ width, height: 780 })
    await backend(page, baseURL!, [])
    await open(page, PAGE)
    await page.getByRole('button', { name: /^Offenbach-Wetterpark: compare/ }).click()
    await expect(page.getByTestId('live-estimate-difference')).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
    const box = page.locator('.live-estimate-tablebox')
    expect(await box.evaluate(element => element.scrollWidth - element.clientWidth)).toBeLessThanOrEqual(0)
  })
}

for (const mode of ['light', 'dark'] as const) {
  test(`a comparison breaks no rule of WCAG 2.2 AA in the ${mode} theme`, async ({ page, baseURL }) => {
    await page.addInitScript(scheme => localStorage.setItem('nuxt-color-mode', scheme), mode)
    await backend(page, baseURL!, [])
    await open(page, PAGE)
    await page.getByRole('button', { name: /^Offenbach-Wetterpark: compare/ }).click()
    await expect(page.getByTestId('live-estimate-difference')).toBeVisible()
    // the buttons of the places give up their marking with a fade, which would be scanned halfway
    await page.waitForTimeout(500)
    await page.locator('.live-estimate-mapbox').evaluate(element => element.scrollIntoView({ block: 'center' }))
    const found = await new AxeBuilder({ page }).include('[data-testid="live-estimate"]').withTags(WCAG_TAGS).exclude('.leaflet-control-attribution').analyze()
    expect(found.violations.map(violation => `${violation.id}: ${violation.nodes.map(node => node.target).join()}`)).toEqual([])
  })
}
