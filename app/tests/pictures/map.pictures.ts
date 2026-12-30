import process from 'node:process'
import { expect, test } from '@playwright/test'
import { recorded, RECORDED_AT, recordedBackend, unpacked } from './recording'
import { between, eachScreen, shot } from './shots'
import { expectLevel, serveTiles, tileCounts } from './tiles'

// The pictures of `docs/web-app/map.md`: DWD's measuring station Hamburg-Fuhlsbüttel, 01975, picked on the map.
//
// The data is recorded. The map's tiles are a stand-in, and OpenStreetMap's own with `--real-map` alone (tiles.ts)

const RECORDED = recorded('map')
// the datasets are the History's, the forecast and the warnings the Forecast's
const HISTORY = recorded('history')
const FORECAST = recorded('forecast')

function answers(path: string, query: URLSearchParams) {
  if (path === 'coverage')
    return HISTORY.coverage
  if (path === 'alerts')
    return FORECAST.alerts
  if (path === 'stations') {
    if (query.get('network') === 'mosmix')
      return RECORDED.mosmix
    if (query.get('parameters')?.startsWith('annual/'))
      return query.get('periods') === 'recent' ? RECORDED.recent : RECORDED.historical
    return RECORDED.measured
  }
  if (path === 'values')
    return unpacked(query.get('network') === 'mosmix' ? FORECAST.values : RECORDED.stripes)
}

eachScreen(({ theme, screen, viewport }) => {
  test('the Map', async ({ page, baseURL }) => {
    test.setTimeout(120_000)
    await page.context().addCookies([{ name: 'wd_lang_pick', value: 'en', url: baseURL! }])
    await page.clock.setFixedTime(RECORDED_AT)
    const backend = await recordedBackend(page, baseURL!, answers)
    // the level the map opens at for a station of a link
    const lastMap = await serveTiles(page, 8)
    await page.goto('/map?layer=measured&station=01975')
    // Leaflet fades a tile in by the clock, which stands still here: the tiles are shown at once
    await page.addStyleTag({ content: '.leaflet-tile { opacity: 1 !important; }' })
    const stage = page.locator('[data-tour="map-stage"]')
    await expect(stage.locator('img.leaflet-tile-loaded').first()).toBeVisible()
    await expect(page.getByText('Open the climate stripes')).toBeVisible()
    await expect(stage.locator('img.leaflet-tile:not(.leaflet-tile-loaded)')).toHaveCount(0)
    await expect(page.getByTestId('day-rows')).toBeVisible()
    await backend.idle()
    await page.evaluate(() => document.fonts.ready.then(() => {}))
    await page.mouse.move(0, 0)
    await page.waitForTimeout(1500)
    // a phone's map is one screen high
    if (screen === 'narrow') {
      await page.setViewportSize({ width: viewport.width, height: 704 })
      await page.waitForTimeout(1500)
      await expect(stage.locator('img.leaflet-tile:not(.leaflet-tile-loaded)')).toHaveCount(0)
    }
    await expectLevel(stage, 8)
    await stage.scrollIntoViewIfNeeded()
    await shot(page, 'map', `map-${screen}-${theme}`, await between(stage, stage))
    // the choice of the layer, in the narrow layout on both screens: the page shows it small
    if (screen === 'narrow') {
      const layers = page.locator('[data-tour="map-layers"]')
      await layers.getByRole('button').first().click()
      await page.waitForTimeout(800)
      const top = (await stage.boundingBox())!
      const last = (await page.getByText('Group stations').boundingBox())!
      await shot(page, 'map', `map-layers-${theme}`, { x: 0, y: top.y, width: 390, height: last.y + last.height + 18 - top.y })
      await page.keyboard.press('Escape')
    }
    lastMap()
    if (screen === 'narrow') {
      await page.setViewportSize({ width: viewport.width, height: 1800 })
      const title = page.getByRole('heading', { name: 'Hamburg-Fuhlsbüttel' })
      await title.scrollIntoViewIfNeeded()
      await title.evaluate(element => window.scrollBy(0, element.getBoundingClientRect().top - 90))
      await page.waitForTimeout(800)
      const from = (await title.boundingBox())!
      // down to the end of the forecast's days and the link under them
      const to = (await page.getByText('Open the forecast').boundingBox())!
      await shot(page, 'map', `panel-${theme}`, { x: 0, y: from.y - 16, width: 390, height: to.y + to.height - from.y + 40 })
    }
    expect(backend.unanswered).toEqual([])
    expect(tileCounts().wanted).toBeGreaterThan(0)
    const { wanted, downloaded } = tileCounts()
    process.stdout.write(`map tiles of this run so far: ${wanted} shown, ${downloaded} downloaded from OpenStreetMap\n`)
  })
})
