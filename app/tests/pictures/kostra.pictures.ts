import process from 'node:process'
import { expect, test } from '@playwright/test'
import { recorded, RECORDED_AT, recordedBackend } from './recording'
import { between, bottomOf, eachScreen, rendered, shot, under } from './shots'
import { expectLevel, serveTiles, tileCounts } from './tiles'

// The pictures of `docs/web-app/heavy-rainfall.md`: the design rainfall of a point in Berlin, 52.52 N, 13.40 E.
//
// The data is recorded. The map's tiles are a stand-in, and OpenStreetMap's own with `--real-map` alone (tiles.ts)

const RECORDED = recorded('kostra')

function answers(path: string) {
  return { kostra: RECORDED.kostra, providers: RECORDED.providers }[path]
}

eachScreen(({ theme, screen, viewport }) => {
  test('the Heavy rainfall', async ({ page, baseURL }) => {
    test.setTimeout(120_000)
    await page.context().addCookies([{ name: 'wd_lang_pick', value: 'en', url: baseURL! }])
    await page.clock.setFixedTime(RECORDED_AT)
    const backend = await recordedBackend(page, baseURL!, answers)
    // the level the map opens at for the cell of a point. Only a phone's picture has the map: on a wide screen no tile
    // is asked of OpenStreetMap
    await serveTiles(page, screen === 'narrow' ? 11 : -1)
    await page.setViewportSize({ width: viewport.width, height: 1800 })
    await page.goto('/kostra?lat=52.52&lon=13.4')
    await page.addStyleTag({ content: '.leaflet-tile { opacity: 1 !important; }' })
    const map = page.getByTestId('kostra-stage-map')
    const result = page.getByTestId('kostra-result')
    await expect(map.locator('img.leaflet-tile-loaded').first()).toBeVisible()
    await expect(result.getByRole('table')).toBeVisible()
    await rendered(page, backend)
    await expect(map.locator('img.leaflet-tile:not(.leaflet-tile-loaded)')).toHaveCount(0)

    await expectLevel(map, 11)

    // the point: its card and the map with the grid cell, in the narrow layout on both screens
    if (screen === 'narrow') {
      const panel = page.getByTestId('kostra-panel')
      await under(panel, 80)
      await shot(page, 'heavy-rainfall', `map-point-${theme}`, await between(panel, map))
    }

    // the top picture: the header and the result, on a wide screen with the table down to a whole row, on a phone the
    // chart alone, as the table is wider than the screen
    // the chart draws itself when its library has loaded
    await expect(result.locator('[data-drawn="true"]').first()).toBeVisible()
    await under(result, screen === 'narrow' ? 60 : 80)
    await rendered(page, backend)
    const end = screen === 'wide'
      ? await bottomOf(result.getByRole('row').filter({ hasText: /^1 h/ }))
      : await bottomOf(result.locator('figure, .kostra-chart, svg').first()) + 12
    await shot(page, 'heavy-rainfall', `result-${screen}-${theme}`, { x: 0, y: 0, width: viewport.width, height: end })
    expect(backend.unanswered).toEqual([])
    expect(tileCounts().wanted).toBeGreaterThan(0)
    const { wanted, downloaded } = tileCounts()
    process.stdout.write(`map tiles of this run so far: ${wanted} shown, ${downloaded} downloaded from OpenStreetMap\n`)
  })
})
