import { expect, test } from '@playwright/test'
import { mockBackend } from './accessibility/mock-backend'
import { gotoWaitsForHydration } from './hydration'

// The climate of a place (GH-4791), in a browser, with the backend answered by the accessibility spec's mock (`tests/helpers/climate-answer.ts` makes the
// statistics): the page from a link, its figures, the reference period, the source of the stations, the narrowest phone and the keyboard.

gotoWaitsForHydration(test)
test.use({ locale: 'en-US', viewport: { width: 1280, height: 900 } })

const LINK = '/climate?station=00011'
const statistics = (requests: string[]) => requests.filter(url => url.includes('/api/statistics'))

test.describe('the climate of a place', () => {
  test('shows the chart and the table of a link, and averages another period without asking again', async ({ page, baseURL }) => {
    const backend = await mockBackend(page, baseURL!)
    const requests: string[] = []
    page.on('request', request => requests.push(request.url()))
    await page.goto(LINK)
    const result = page.getByTestId('climate-result')
    await expect(result.getByRole('heading', { name: 'Climate chart, 1991–2020' })).toBeVisible()
    await expect(result.getByRole('img')).toHaveAccessibleName(/1991–2020.*Temperature in °C/s)
    await expect(page.getByTestId('climate-scale')).toContainText('10 °C is level with 20 mm')
    await backend.idle()
    expect(backend.unanswered).toEqual([])
    expect(statistics(requests)).toHaveLength(2)

    await result.getByRole('button', { name: 'Show as table' }).click()
    const table = result.getByRole('table')
    await expect(table.locator('tbody tr')).toHaveCount(13)
    await expect(table.getByRole('columnheader')).toHaveCount(5)

    await page.getByRole('combobox', { name: 'Reference period' }).click()
    await page.getByRole('option', { name: '1961–1990' }).click()
    await expect(result.getByRole('heading', { name: 'Climate chart, 1961–1990' })).toBeVisible()
    await expect(page).toHaveURL(/reference=1961-1990/)
    expect(statistics(requests)).toHaveLength(2)
  })

  test('offers the stations of GHCN daily, and reads one from a link with the midpoint as its mean', async ({ page, baseURL }) => {
    const backend = await mockBackend(page, baseURL!)
    await page.goto('/climate')
    await expect(page.getByTestId('climate-result')).toHaveCount(0)
    await page.getByRole('radio', { name: /Worldwide/ }).click()
    await expect(page).toHaveURL(/provider=noaa&network=ghcn/)
    await page.goto('/climate?provider=noaa&network=ghcn&station=USW00094728')
    const result = page.getByTestId('climate-result')
    await expect(result.getByRole('img')).toBeVisible()
    await expect(result).toContainText('the midpoint of')
    await backend.idle()
    expect(backend.unanswered).toEqual([])
  })

  test('fits 320 px without a sideways scroll', async ({ page, baseURL }) => {
    await mockBackend(page, baseURL!)
    await page.setViewportSize({ width: 320, height: 800 })
    await page.goto(LINK)
    await expect(page.getByTestId('climate-result').getByRole('img')).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320)
  })

  test('opens the picker with the keyboard, moves the focus into it and back', async ({ page, baseURL }) => {
    await mockBackend(page, baseURL!)
    await page.goto(LINK)
    await expect(page.getByTestId('climate-result').getByRole('img')).toBeVisible()
    const change = page.getByRole('button', { name: 'Change', exact: true })
    await change.focus()
    await page.keyboard.press('Enter')
    const done = page.getByRole('button', { name: 'Done', exact: true })
    await expect(done).toHaveAttribute('aria-expanded', 'true')
    await expect(done).not.toBeFocused()
    await done.focus()
    await page.keyboard.press('Enter')
    await expect(change).toBeFocused()
  })

  test('counts the threshold days, read a year by a press and by the keys, and fits 320 px', async ({ page, baseURL }) => {
    await page.setViewportSize({ width: 320, height: 800 })
    const backend = await mockBackend(page, baseURL!)
    await page.goto(LINK)
    await expect(page.getByTestId('climate-result').getByRole('img')).toBeVisible()
    await page.getByRole('radio', { name: 'Threshold days' }).click()
    await expect(page).toHaveURL(/view=days/)
    const days = page.getByTestId('climate-days-result')
    const frost = days.getByRole('slider', { name: /Frost days/ })
    await frost.click({ position: { x: 40, y: 40 } })
    await expect(days.getByTestId('climate-year-readout').first()).toHaveText(/^19\d\d: \d+ days$/)
    await frost.press('End')
    await expect(days.getByTestId('climate-year-readout').first()).toHaveText(/^2025: \d+ days$/)
    await expect(days.getByRole('slider')).toHaveCount(5)
    await backend.idle()
    expect(backend.unanswered).toEqual([])
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320)
  })

  test('lists the records from the months of the chart, without asking again, and fits 320 px', async ({ page, baseURL }) => {
    await page.setViewportSize({ width: 320, height: 800 })
    const backend = await mockBackend(page, baseURL!)
    const requests: string[] = []
    page.on('request', request => requests.push(request.url()))
    await page.goto(LINK)
    const result = page.getByTestId('climate-result')
    await expect(result.getByRole('img')).toBeVisible()
    await page.getByRole('radio', { name: 'Records' }).click()
    await expect(page).toHaveURL(/view=records/)
    await expect(result.getByRole('table')).toHaveCount(6)
    await expect(result).toContainText('measured and complete months')
    await backend.idle()
    expect(backend.unanswered).toEqual([])
    expect(statistics(requests)).toHaveLength(2)
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320)
  })
})
