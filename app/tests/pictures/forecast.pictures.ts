import { expect, test } from '@playwright/test'
import { recorded, RECORDED_AT, recordedBackend, unpacked } from './recording'
import { between, eachScreen, shot } from './shots'

// The pictures of `docs/web-app/forecast.md`: the forecast of Hamburg-Fuhlsbüttel, MOSMIX station 10147

const RECORDED = recorded('forecast')

function answers(path: string, query: URLSearchParams) {
  const network = query.get('network')
  if (path === 'stations') {
    if (network === 'mosmix')
      return query.get('parameters') === 'hourly/snow' ? RECORDED.snowStations : RECORDED.station
    return { observation: RECORDED.observationStation, uvi: RECORDED.uvStation, pollen: RECORDED.pollenStations }[network!]
  }
  if (path === 'values')
    return { mosmix: unpacked(RECORDED.values), uvi: RECORDED.uv, pollen: RECORDED.pollen }[network!]
  return { issues: RECORDED.issues, alerts: RECORDED.alerts }[path]
}

eachScreen(({ theme, screen, viewport }) => {
  test('the Forecast', async ({ page, baseURL }) => {
    test.setTimeout(120_000)
    await page.context().addCookies([{ name: 'wd_lang_pick', value: 'en', url: baseURL! }])
    await page.clock.setFixedTime(RECORDED_AT)
    const backend = await recordedBackend(page, baseURL!, answers)
    await page.goto('/meteogram?station=10147')
    // a phone starts with the day rows (Compact), a wider screen with the chart
    const toolbar = page.getByRole('radiogroup').filter({ hasText: 'Compact' }).first()
    await expect(toolbar).toBeVisible()
    const chart = page.locator('[data-tour="forecast-chart"] svg').first()
    if (screen === 'wide')
      await expect(chart).toBeVisible()
    const rendered = async () => {
      await backend.idle()
      await page.evaluate(() => document.fonts.ready.then(() => {}))
      await page.mouse.move(0, 0)
      await page.waitForTimeout(800)
    }
    await rendered()

    // the choice of the station, in the narrow layout: the page shows it small
    if (screen === 'narrow') {
      const station = page.locator('[data-tour="forecast-station"]')
      // with the choice opened: it is one line once a station is shown
      await page.getByTestId('forecast-station-change').click()
      await rendered()
      await shot(page, 'forecast', `station-${theme}`, await between(station, station))
      await page.getByTestId('forecast-station-change').click()
      await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur())
    }

    // the top picture: the header, which names the tool, and under it the chart from its buttons on
    if (screen === 'narrow')
      await page.setViewportSize({ width: viewport.width, height: 704 })
    const under = async (gap: number) => toolbar.evaluate((element, gap) => window.scrollBy(0, element.getBoundingClientRect().top - gap), gap)
    await under(0)
    await page.waitForTimeout(400)
    await under(screen === 'narrow' ? 70 : 100)
    await rendered()
    // on a wide screen down to the end of the chart's card, on a phone one screen
    const drawn = screen === 'wide' ? (await page.locator('[data-tour="forecast-chart"]').boundingBox())! : undefined
    await shot(page, 'forecast', `result-${screen}-${theme}`, { x: 0, y: 0, width: viewport.width, height: drawn ? drawn.y + drawn.height + 8 : 704 })

    if (screen === 'narrow') {
      await page.setViewportSize(viewport)
      await toolbar.getByText('Chart', { exact: true }).click()
      await expect(chart).toBeVisible()
      // tall enough for every panel at once, so that the picture ends where the chart does
      await page.setViewportSize({ width: viewport.width, height: 1800 })
      await rendered()
      await toolbar.scrollIntoViewIfNeeded()
      const from = (await toolbar.boundingBox())!
      const to = (await page.locator('[data-tour="forecast-chart"]').boundingBox())!
      await shot(page, 'forecast', `chart-${theme}`, { x: 0, y: from.y - 8, width: viewport.width, height: to.y + to.height - from.y + 16 })
    }
    expect(backend.unanswered).toEqual([])
  })
})
