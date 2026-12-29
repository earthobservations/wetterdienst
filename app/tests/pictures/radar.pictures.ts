import { Buffer } from 'node:buffer'
import process from 'node:process'
import { expect, test } from '@playwright/test'
import { recorded, recordedBackend } from './recording'
import { between, bottomOf, eachScreen, padded, rendered, shot, under } from './shots'
import { expectLevel, serveTiles, tileCounts } from './tiles'

// The pictures of `docs/web-app/radar.md`: the radar as it was at 20:50 UTC on 29 December 2026. One frame of the loop
// is recorded, and shown for every time of it.
//
// The data is recorded. The map's tiles are a stand-in, and OpenStreetMap's own with `--real-map` alone (tiles.ts)

const RECORDED = recorded('radar')
const FRAME = Buffer.from(RECORDED.frame, 'base64')

function answers(path: string) {
  return { 'radar/frames': RECORDED.frames, 'storm-cells': RECORDED.stormCells }[path]
}

eachScreen(({ theme, screen, viewport }) => {
  test('the Radar', async ({ page, baseURL }) => {
    test.setTimeout(120_000)
    await page.context().addCookies([{ name: 'wd_lang_pick', value: 'en', url: baseURL! }])
    await page.clock.setFixedTime(new Date(Date.parse(RECORDED.now) + 3 * 60_000))
    const backend = await recordedBackend(page, baseURL!, answers)
    await page.route(url => url.pathname === '/api/radar/frame', route => route.fulfill({ contentType: 'image/png', body: FRAME }))
    // the level the map of Germany opens at
    const lastMap = await serveTiles(page, screen === 'wide' ? 6 : 5)
    if (screen === 'narrow')
      await page.setViewportSize({ width: viewport.width, height: 704 })
    await page.goto('/radar')
    // Leaflet fades a tile in by the clock, which stands still here: the tiles are shown at once
    await page.addStyleTag({ content: '.leaflet-tile { opacity: 1 !important; }' })
    const stage = page.getByTestId('radar-stage')
    await expect(stage.locator('img.leaflet-tile-loaded').first()).toBeVisible()
    await expect(stage.locator('img.leaflet-image-layer').first()).toBeVisible()
    await rendered(page, backend)
    await expect(stage.locator('img.leaflet-tile:not(.leaflet-tile-loaded)')).toHaveCount(0)

    await expectLevel(stage, screen === 'wide' ? 6 : 5)

    // the top picture: the header, the map and, on a wide screen, the player under it. The loop is at rest, as the page
    // was opened asking for less motion, so it shows the same frame in every run
    const player = page.getByTestId('radar-player')
    // a wide screen's picture ends above the line that says the loop did not start, which most readers never see; a
    // phone's ends with the map, as the player under it is cut by the bar of the tools
    const end = screen === 'wide' ? await bottomOf(page.getByTestId('radar-track-key')) + 8 : await bottomOf(stage.locator('.leaflet-container').first())
    await shot(page, 'radar', `map-${screen}-${theme}`, { x: 0, y: 0, width: viewport.width, height: end })

    lastMap()

    if (screen === 'narrow') {
      await page.setViewportSize({ width: viewport.width, height: 1800 })
      await rendered(page, backend)
      // Most readers never see the line about a system that asks for less motion, so the setting goes for the picture of
      // the player, which starts the loop: it is paused and stepped back to the newest measured frame
      await page.emulateMedia({ reducedMotion: 'no-preference' })
      await page.getByTestId('radar-player').getByRole('button', { name: 'Pause', exact: true }).click()
      const time = page.getByTestId('radar-time')
      const newest = new Date(RECORDED.now).toISOString().slice(11, 16)
      for (let step = 0; step < RECORDED.frames.frames.length; step++) {
        const shown = (await time.textContent())!.trim().slice(0, 5)
        if (shown === newest)
          break
        await page.getByTestId(shown < newest ? 'radar-step-forward' : 'radar-step-back').click()
      }
      await expect(time).toContainText(newest)
      await expect(page.getByTestId('radar-reduced-motion')).toHaveCount(0)
      await rendered(page, backend)
      const legend = page.getByTestId('radar-legend')
      await under(player, 80)
      await shot(page, 'radar', `player-${theme}`, padded(await between(player, legend), 12))
      const cells = page.getByText('Thunderstorm cells', { exact: true }).locator('xpath=ancestor::section[1]')
      await under(cells, 80)
      await shot(page, 'radar', `cells-${theme}`, padded(await between(cells, cells), 8))
    }
    expect(backend.unanswered).toEqual([])
    expect(tileCounts().wanted).toBeGreaterThan(0)
    const { wanted, downloaded } = tileCounts()
    process.stdout.write(`map tiles of this run so far: ${wanted} shown, ${downloaded} downloaded from OpenStreetMap\n`)
  })
})
