import { expect, test } from '@playwright/test'
import { recorded, RECORDED_AT, recordedBackend, unpacked } from './recording'
import { between, eachScreen, padded, shot } from './shots'

// The pictures of `docs/web-app/climate-stripes.md`: the temperature of Hohenpeißenberg, DWD station 02290, from 1781

const RECORDED = recorded('stripes')

function answers(path: string, query: URLSearchParams) {
  if (path === 'stations')
    return query.get('periods') === 'recent' ? RECORDED.recent : RECORDED.historical
  if (path === 'values')
    return unpacked(RECORDED.values)
}

eachScreen(({ theme, screen, viewport }) => {
  test('the climate stripes', async ({ page, baseURL }) => {
    test.setTimeout(120_000)
    await page.context().addCookies([{ name: 'wd_lang_pick', value: 'en', url: baseURL! }])
    await page.clock.setFixedTime(RECORDED_AT)
    const backend = await recordedBackend(page, baseURL!, answers)
    await page.goto('/stripes?station=02290&start_year=1781')
    const rendered = async () => {
      await backend.idle()
      await page.evaluate(() => document.fonts.ready.then(() => {}))
      await page.mouse.move(0, 0)
      await page.waitForTimeout(800)
    }
    const show = page.getByRole('button', { name: 'Show', exact: true })
    await expect(show).toBeEnabled()
    await rendered()
    // the choice of the station, in the narrow layout: the page shows it small
    if (screen === 'narrow') {
      const years = page.locator('[data-tour="stripes-years"]')
      const station = page.locator('[data-tour="stripes-station"]')
      await station.scrollIntoViewIfNeeded()
      await shot(page, 'climate-stripes', `station-${theme}`, padded(await between(station, years), 12))
    }
    await show.click()
    const chart = page.locator('[data-tour="stripes-chart"]')
    await expect(chart.locator('svg').first()).toBeVisible()
    await rendered()

    if (screen === 'narrow')
      await page.setViewportSize({ width: viewport.width, height: 704 })
    const style = page.getByRole('radiogroup').filter({ hasText: 'Bars' }).first()
    const under = async (gap: number) => style.evaluate((element, gap) => window.scrollBy(0, element.getBoundingClientRect().top - gap), gap)
    await under(0)
    await page.waitForTimeout(400)
    await under(screen === 'narrow' ? 70 : 100)
    await rendered()
    const bottom = (await chart.boundingBox())!
    await shot(page, 'climate-stripes', `result-${screen}-${theme}`, { x: 0, y: 0, width: viewport.width, height: screen === 'narrow' ? 704 : bottom.y + bottom.height + 12 })

    if (screen === 'narrow') {
      await page.setViewportSize(viewport)
      await style.getByText('Table', { exact: true }).click()
      await rendered()
      await style.scrollIntoViewIfNeeded()
      const from = (await style.boundingBox())!
      await shot(page, 'climate-stripes', `table-${theme}`, { x: 0, y: from.y - 8, width: viewport.width, height: await (async () => {
        // down to the end of the tenth year, so that no row is cut
        const row = (await chart.getByRole('row').nth(10).boundingBox())!
        return row.y + row.height - from.y + 8
      })() })
    }
    expect(backend.unanswered).toEqual([])
  })
})
