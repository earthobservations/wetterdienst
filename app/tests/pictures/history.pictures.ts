import { expect, test } from '@playwright/test'
import { recorded, RECORDED_AT, recordedBackend } from './recording'
import { between, eachScreen, shot } from './shots'

// The pictures of `docs/web-app/history.md`: the history of Hamburg-Fuhlsbüttel, DWD station 01975

const RECORDED = recorded('history')
const PATH = '/history?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&stations=01975'

function answers(path: string) {
  return { coverage: RECORDED.coverage, stations: RECORDED.stations, history: RECORDED.history }[path]
}

eachScreen(({ theme, screen, viewport }) => {
  test('the History', async ({ page, baseURL }) => {
    test.setTimeout(120_000)
    await page.context().addCookies([{ name: 'wd_lang_pick', value: 'en', url: baseURL! }])
    await page.clock.setFixedTime(RECORDED_AT)
    const backend = await recordedBackend(page, baseURL!, answers)
    await page.goto(PATH)
    const rendered = async () => {
      await backend.idle()
      await page.evaluate(() => document.fonts.ready.then(() => {}))
      await page.mouse.move(0, 0)
      await page.waitForTimeout(800)
    }
    const show = page.locator('[data-tour="history-show"]')
    await expect(show).toBeEnabled()
    await rendered()
    // the choice of the station, in the narrow layout: the page shows it small
    if (screen === 'narrow') {
      const station = page.locator('[data-tour="history-station"]')
      await station.scrollIntoViewIfNeeded()
      await shot(page, 'history', `station-${theme}`, await between(station, station))
    }
    await show.click()
    const geography = page.locator('[data-tour="history-geography"]')
    await expect(geography).toBeVisible()
    await geography.getByRole('button').first().click()
    await rendered()

    // a phone's screen tall enough for the whole card, so that the bar below covers no row
    if (screen === 'narrow')
      await page.setViewportSize({ width: viewport.width, height: 842 })
    // a phone's table scrolls sideways, which a picture cannot: its letters are smaller here, so that no column is cut
    if (screen === 'narrow')
      await page.addStyleTag({ content: '[data-tour="history-geography"] :is(th, td) { font-size: 9px !important; padding: 6px 3px !important; }' })
    // the card of the station's history from its head on, under the header of the page
    const head = page.getByText('Station history', { exact: true }).last()
    const under = async (gap: number) => head.evaluate((element, gap) => window.scrollBy(0, element.getBoundingClientRect().top - gap), gap)
    await under(0)
    await page.waitForTimeout(400)
    await under(screen === 'narrow' ? 72 : 80)
    await rendered()
    const end = (await page.getByRole('button', { name: 'Missing data history' }).boundingBox())!
    await shot(page, 'history', `result-${screen}-${theme}`, { x: 0, y: 0, width: viewport.width, height: screen === 'narrow' ? 842 : end.y + end.height + 36 })
    expect(backend.unanswered).toEqual([])
  })
})
