import type { Locator, Page } from '@playwright/test'
import { Buffer } from 'node:buffer'
import process from 'node:process'
import { expect } from '@playwright/test'

// The map tiles of the pictures. OpenStreetMap's tile servers are run by volunteers and paid by donations
// (https://operations.osmfoundation.org/policies/tiles/), so a picture run asks them for nothing: every tile is a
// stand-in made here. `pnpm docs:pictures --real-map` is the one final run that asks for the real ones, and of those
// only the tiles of the zoom level a picture shows, each once for all pictures of the run.

/** Whether the run was asked for OpenStreetMap's own tiles (`--real-map`, scripts/docs-pictures.mjs) */
export const REAL_MAP = process.env.PICTURES_REAL_MAP === '1'

/** A pale square with a darker edge: the map of a run without `--real-map` */
const STAND_IN = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAIAAACQkWg2AAAAHUlEQVR42mM4cfYISYgBiB89u0M8GtUwqmHoaAAAyjabCtka/ukAAAAASUVORK5CYII=', 'base64')

const USER_AGENT = 'docs-pictures/1.0 (screenshots for documentation, one run at a release)'

/** The tiles the run has, by their address without the server's letter: light and dark, wide and narrow share them */
const downloaded = new Map<string, Buffer>()

/** The addresses asked for at the zoom level of a picture, which is what a run with `--real-map` downloads */
const wanted = new Set<string>()

/** The answer that refused a tile: after it nothing more is asked for */
let refused: string | undefined

export const tileCounts = () => ({ wanted: wanted.size, downloaded: downloaded.size })

/**
 * Answers the map's tiles of a page. Call it after `mockBackend`: the later route is asked first.
 *
 * @param page The page the pictures are taken of
 * @param zoom The zoom level the pictures show; the levels passed on the way there are never in one
 * @returns To call after the page's last picture with a map: from then on every tile is a stand-in
 */
export async function serveTiles(page: Page, zoom: number): Promise<() => void> {
  let shown = true
  await page.route(url => url.hostname === 'tile.openstreetmap.org' || url.hostname.endsWith('.tile.openstreetmap.org'), async (route) => {
    const tile = new URL(route.request().url()).pathname
    if (!shown || tile.split('/')[1] !== String(zoom))
      return route.fulfill({ contentType: 'image/png', body: STAND_IN })
    wanted.add(tile)
    if (!REAL_MAP)
      return route.fulfill({ contentType: 'image/png', body: STAND_IN })
    let body = downloaded.get(tile)
    if (!body) {
      if (refused)
        return route.abort()
      // What the policy asks: a User-Agent that says what asks (the emulated browser's own would claim to be a person's)
      // and the Referer of the page that shows the map. Only these are sent: an intercepted request would otherwise ask
      // past the servers' caches (`Cache-Control: no-cache`), which the policy forbids
      const sent = await route.request().allHeaders()
      const response = await route.fetch({ headers: { 'accept': sent.accept ?? 'image/*', 'referer': sent.referer!, 'user-agent': USER_AGENT } })
      if (!response.ok()) {
        refused = `${tile}: ${response.status()} from OpenStreetMap; do not run again before you know why`
        throw new Error(refused)
      }
      body = await response.body()
      downloaded.set(tile, body)
    }
    return route.fulfill({ contentType: 'image/png', body })
  })
  return () => {
    shown = false
  }
}

/**
 * Holds the map's front layer to the zoom level given to `serveTiles`. A map that opens at another level would show
 * the stand-in, in a run with `--real-map` too.
 */
export async function expectLevel(map: Locator, zoom: number): Promise<void> {
  // Leaflet keeps a layer for each level it has passed and puts the current one in front
  await expect.poll(() => map.locator('.leaflet-tile-pane .leaflet-tile-container').evaluateAll((layers) => {
    const front = (layers as HTMLElement[]).sort((a, b) => Number(b.style.zIndex) - Number(a.style.zIndex))[0]
    return [...new Set([...front?.querySelectorAll('img') ?? []].map(img => new URL(img.src).pathname.split('/')[1]))]
  })).toEqual([String(zoom)])
}
