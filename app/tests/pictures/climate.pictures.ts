import { expect, test } from '@playwright/test'
import { recorded, RECORDED_AT, recordedBackend } from './recording'
import { bottomOf, eachScreen, rendered, shot } from './shots'

// The pictures of `docs/web-app/climate.md`: the climate chart, the threshold days and the records of Hamburg-Fuhlsbüttel, 1991 to 2020. The data is recorded, and the page has no map

const RECORDED = recorded('climate')

function answers(path: string, query: URLSearchParams) {
  if (path === 'stations')
    return query.get('provider') === 'dwd' ? RECORDED.stations : undefined
  if (path === 'statistics' && query.get('aggregate') === 'count')
    return RECORDED.days[query.get('filter')!]
  if (path === 'statistics')
    return query.get('aggregate') === 'sum' ? RECORDED.precipitation : RECORDED.temperature
  return undefined
}

eachScreen(({ theme, screen, viewport }) => {
  test('the Climate of a place', async ({ page, baseURL }) => {
    test.setTimeout(120_000)
    await page.context().addCookies([{ name: 'wd_lang_pick', value: 'en', url: baseURL! }])
    await page.clock.setFixedTime(RECORDED_AT)
    const backend = await recordedBackend(page, baseURL!, answers)
    await page.setViewportSize({ width: viewport.width, height: 1800 })
    await page.goto('/climate?station=01975')
    const result = page.getByTestId('climate-result')
    await expect(result.getByRole('img')).toBeVisible()
    await rendered(page, backend)
    // the top picture: the page's head, the station and the chart, down to the line that says how it is scaled
    const end = await bottomOf(page.getByTestId('climate-scale')) + 6
    await shot(page, 'climate', `result-${screen}-${theme}`, { x: 0, y: 0, width: viewport.width, height: end })
    expect(backend.unanswered).toEqual([])
  })

  test('the threshold days', async ({ page, baseURL }) => {
    test.setTimeout(120_000)
    await page.context().addCookies([{ name: 'wd_lang_pick', value: 'en', url: baseURL! }])
    await page.clock.setFixedTime(RECORDED_AT)
    const backend = await recordedBackend(page, baseURL!, answers)
    await page.setViewportSize({ width: viewport.width, height: 1800 })
    await page.goto('/climate?station=01975&view=days')
    const result = page.getByTestId('climate-days-result')
    await expect(result.getByRole('slider')).toHaveCount(5)
    await rendered(page, backend)
    // the views and the reference period with the first two charts
    const card = (await page.getByRole('radio', { name: 'Threshold days' }).boundingBox())!
    const end = await bottomOf(result.getByTestId('climate-year-readout').nth(1)) + 12
    await shot(page, 'climate', `days-${screen}-${theme}`, { x: 0, y: card.y - 16, width: viewport.width, height: end - card.y + 16 })
    expect(backend.unanswered).toEqual([])
  })

  test('the records', async ({ page, baseURL }) => {
    test.setTimeout(120_000)
    await page.context().addCookies([{ name: 'wd_lang_pick', value: 'en', url: baseURL! }])
    await page.clock.setFixedTime(RECORDED_AT)
    const backend = await recordedBackend(page, baseURL!, answers)
    await page.setViewportSize({ width: viewport.width, height: 2400 })
    await page.goto('/climate?station=01975&view=records')
    const result = page.getByTestId('climate-result')
    await expect(result.getByRole('table')).toHaveCount(6)
    await rendered(page, backend)
    // the views and the reference period with the lists: all of them on a desktop, the first two on a phone
    const card = (await page.getByRole('radio', { name: 'Records' }).boundingBox())!
    const end = await bottomOf(result.getByTestId(screen === 'wide' ? 'climate-left-out' : 'climate-records-coldestYears')) + 12
    await shot(page, 'climate', `records-${screen}-${theme}`, { x: 0, y: card.y - 16, width: viewport.width, height: end - card.y + 16 })
    expect(backend.unanswered).toEqual([])
  })
})
