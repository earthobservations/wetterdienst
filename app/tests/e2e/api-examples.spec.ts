import type { Page, Route } from '@playwright/test'
import { expect, test } from '@playwright/test'
import { gotoWaitsForHydration } from './hydration'

// The examples of the API page (GH-5368), in a browser, with the REST API answered here: nothing is asked before the press, the answer
// with its units and credit, an answer with nothing in it, a refused request, a late answer of another question, a phone and the keyboard.

gotoWaitsForHydration(test)
test.use({ locale: 'en-US', viewport: { width: 1280, height: 900 } })

const PROVIDER = { attribution: 'Source: Deutscher Wetterdienst', license: { name: 'CC BY 4.0', spdx_id: 'CC-BY-4.0', url: 'https://creativecommons.org/licenses/by/4.0/' } }
const YESTERDAY = {
  metadata: { provider: PROVIDER, parameters: [{ name: 'temperature_air_max_2m', unit_symbol: '°C' }] },
  values: [{ timestamp: '2026-01-15T00:00:00+00:00', parameter: 'temperature_air_max_2m', value: 4.2 }],
}
const FROST = { metadata: { provider: PROVIDER }, series: [{ groups: [{ year: 2024, count: 40, complete: true }, { year: 2025, count: 12, complete: false }] }] }

/** Answers the data routes and keeps what was asked */
async function api(page: Page, answer: (route: Route, path: string) => Promise<void> | void) {
  const asked: URL[] = []
  await page.route('**/api/v1/**', async (route) => {
    const url = new URL(route.request().url())
    asked.push(url)
    await answer(route, url.pathname.replace('/api/v1/', ''))
  })
  return asked
}

const json = (route: Route, body: unknown, status = 200) => route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
const example = (page: Page) => page.locator('#api-example')
const run = (page: Page) => example(page).getByRole('button', { name: 'Run', exact: true })
const pick = (page: Page, title: string) => page.getByRole('button', { name: title, exact: true }).click()

test.describe('the examples of the API page', () => {
  test('asks nothing before the press, then shows the values with their units and the provider\'s credit', async ({ page }) => {
    const asked = await api(page, route => json(route, YESTERDAY))
    await page.goto('/api')
    await expect(run(page)).toBeEnabled()
    // the address shown is the one the reader is on
    await expect(example(page).getByRole('region', { name: 'REST' })).toContainText(`${new URL(page.url()).origin}/api/v1/values`)
    expect(asked).toEqual([])

    await run(page).click()
    const answer = page.getByTestId('api-example-answer')
    await expect(answer.getByRole('columnheader', { name: 'Maximum temperature (2 m), °C' })).toBeVisible()
    await expect(answer.getByRole('cell', { name: '4.2' })).toBeVisible()
    await expect(answer.getByTestId('provider-credit-line')).toContainText('Source: Deutscher Wetterdienst')
    await expect(answer.getByRole('link', { name: 'CC BY 4.0' })).toBeVisible()
    expect(asked.map(url => url.pathname)).toEqual(['/api/v1/values'])
    expect(asked[0]!.searchParams.get('with_metadata')).toBe('true')
    expect(asked[0]!.searchParams.has('unit_targets')).toBe(false)

    await answer.getByRole('tab', { name: 'Raw JSON' }).click()
    await expect(answer.getByRole('region', { name: 'Raw JSON' })).toContainText('"values"')
  })

  test('says what the answer is missing', async ({ page }) => {
    await api(page, route => json(route, { ...YESTERDAY, metadata: { ...YESTERDAY.metadata, warnings: [{ code: 'something-new', message: 'Precipitation has no rows.' }] } }))
    await page.goto('/api')
    await run(page).click()
    await expect(page.getByTestId('api-example-answer').getByTestId('response-warnings')).toContainText('Precipitation has no rows.')
  })

  test('keeps to itself what the page says in its own words, and names no control of another page', async ({ page }) => {
    const asked = await api(page, route => json(route, { metadata: { provider: PROVIDER, warnings: [{ code: 'no-alerts-for-place', message: 'No warning of the snapshot has an area that contains the point.' }] }, alerts: [] }))
    await page.goto('/api')
    await pick(page, 'Are there weather warnings?')
    await run(page).click()
    await expect(page.getByTestId('api-example-answer').getByText('Good news: no warning is in force or announced for this place.').last()).toBeVisible()
    await expect(page.getByTestId('response-warnings')).toHaveCount(0)
    expect(asked[0]!.searchParams.get('language')).toBe('en')
  })

  test('says that years without any value are not listed', async ({ page }) => {
    await api(page, route => json(route, { ...FROST, metadata: { provider: PROVIDER, warnings: [{ code: 'no-values-in-groups', message: '6 groups are not listed.' }] } }))
    await page.goto('/api')
    await pick(page, 'How many frost days did each year have?')
    await run(page).click()
    await expect(page.getByTestId('api-example-answer').getByText('Years before the station\'s first value or after its last are not listed.')).toBeVisible()
  })

  test('calls an old radar scan with no cell no all-clear, and says nothing of cells that are elsewhere', async ({ page }) => {
    let code = 'no-storm-cells-for-place'
    await api(page, route => json(route, { metadata: { provider: PROVIDER, warnings: [{ code, message: 'A message of the server.' }] }, cells: [] }))
    await page.goto('/api')
    await pick(page, 'Are there thunderstorms around?')
    await run(page).click()
    const answer = page.getByTestId('api-example-answer')
    await expect(answer.getByText('Good news: no thunderstorm cell within 200 km.').last()).toBeVisible()
    await expect(page.getByTestId('response-warnings')).toHaveCount(0)
    code = 'scan-stale'
    await run(page).click()
    await expect(answer.getByText('The newest radar scan is old, so it cannot say whether there are thunderstorms now.')).toBeVisible()
    await expect(answer.getByText('Good news')).toHaveCount(0)
  })

  test('takes an endpoint button to the question, with the keyboard\'s focus', async ({ page }) => {
    await page.goto('/api')
    await page.getByRole('button', { name: 'kostra', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'How much rain must a drain take?' })).toBeFocused()
  })

  test('marks a year that is not complete', async ({ page }) => {
    await api(page, route => json(route, FROST))
    await page.goto('/api')
    await pick(page, 'How many frost days did each year have?')
    await run(page).click()
    const answer = page.getByTestId('api-example-answer')
    await expect(answer.getByRole('cell', { name: '2025 *' })).toBeVisible()
    await expect(answer.getByRole('cell', { name: '2024', exact: true })).toBeVisible()
    await expect(answer.getByText('Not every day of this year has a value')).toBeVisible()
    await expect(answer.getByRole('img', { name: 'How many frost days did each year have?' }).locator('svg')).toBeVisible()
  })

  test('says that there is no warning as the good answer it is', async ({ page }) => {
    await api(page, route => json(route, { metadata: { provider: PROVIDER }, alerts: [] }))
    await page.goto('/api')
    await pick(page, 'Are there weather warnings?')
    await run(page).click()
    await expect(page.getByTestId('api-example-answer').getByText('Good news: no warning is in force or announced for this place.').last()).toBeVisible()
    await expect(page.getByTestId('api-example-answer').getByRole('table')).toHaveCount(0)
  })

  test('says why a request failed', async ({ page }) => {
    await api(page, route => route.fulfill({ status: 502, contentType: 'application/problem+json', body: JSON.stringify({ detail: 'The provider did not answer.', status: 502 }) }))
    await page.goto('/api')
    await run(page).click()
    await expect(page.getByRole('alert').filter({ hasText: 'The provider did not answer.' })).toBeVisible()
    await expect(page.getByTestId('api-example-answer')).toHaveCount(0)
  })

  test('does not let the answer of one question land under another', async ({ page }) => {
    let release = () => {}
    const held = new Promise<void>(resolve => release = resolve)
    const asked = await api(page, async (route, path) => {
      if (path !== 'values')
        return json(route, FROST)
      await held
      // the page has given the request up by now
      await json(route, YESTERDAY).catch(() => {})
    })
    await page.goto('/api')
    await run(page).click()
    await expect.poll(() => asked.length).toBe(1)
    await pick(page, 'How many frost days did each year have?')
    await expect(run(page)).toBeEnabled()
    release()
    await run(page).click()
    await expect(page.getByTestId('api-example-answer').getByRole('cell', { name: '2024', exact: true })).toBeVisible()
    await expect(page.getByTestId('api-example-answer').getByRole('cell', { name: '4.2' })).toHaveCount(0)
  })

  // DWD publishes a day's values the next morning (about 09:00 UTC): early in the day the default must not be yesterday
  test('asks for the day before yesterday by default, early in the morning', async ({ page }) => {
    await page.clock.setFixedTime(new Date('2026-12-31T06:00:00Z'))
    await page.goto('/api')
    for (const question of ['What was the weather on a day?', 'What was it between the stations?', 'Which station is closest with a value?']) {
      await pick(page, question)
      await expect(page.getByLabel('Date')).toHaveValue('2026-12-29')
      await expect(example(page).getByRole('region', { name: 'REST' })).toContainText('timestamp=2026-12-29')
    }
  })

  test('runs nothing while a field is empty', async ({ page }) => {
    await page.goto('/api')
    await page.getByLabel('Date').fill('')
    await expect(run(page)).toBeDisabled()
    // nor is the incomplete request offered to be opened or copied
    await expect(example(page).getByRole('link', { name: 'Open the answer' })).toHaveCount(0)
    await expect(example(page).getByRole('button', { name: 'Copy' })).toBeDisabled()
    await pick(page, 'How many frost days did each year have?')
    await page.getByLabel('First year').fill('20')
    await expect(run(page)).toBeDisabled()
    await pick(page, 'Who else measures at this station?')
    await page.getByLabel('WMO number').fill('abc')
    await expect(run(page)).toBeDisabled()
  })

  test('is worked with the keyboard: a question, the tab of a language, the run button', async ({ page }) => {
    await api(page, route => json(route, FROST))
    await page.goto('/api')
    await page.getByRole('button', { name: 'How many frost days did each year have?' }).focus()
    await page.keyboard.press('Enter')
    await example(page).getByRole('tab', { name: 'REST' }).focus()
    await page.keyboard.press('ArrowRight')
    await expect(example(page).getByRole('region', { name: 'Python' })).toContainText('statistics("count"')
    await run(page).focus()
    await page.keyboard.press('Enter')
    await expect(page.getByTestId('api-example-answer')).toBeVisible()
  })

  test('on a phone: the copy button stands above the code, and the page does not scroll sideways', async ({ page }) => {
    await page.setViewportSize({ width: 320, height: 700 })
    await api(page, route => json(route, YESTERDAY))
    await page.goto('/api')
    const button = await example(page).getByRole('button', { name: 'Copy' }).boundingBox()
    const code = await example(page).getByRole('region', { name: 'REST' }).locator('code').boundingBox()
    expect(button!.y + button!.height).toBeLessThanOrEqual(code!.y)
    await run(page).click()
    await expect(page.getByTestId('api-example-answer')).toBeVisible()
    await example(page).getByText('What the parts mean').click()
    expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0)
  })
})
