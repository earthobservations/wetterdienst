import type { Locator, Page } from '@playwright/test'
import { Buffer } from 'node:buffer'
import { mkdirSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import process from 'node:process'
import { test } from '@playwright/test'
import { REAL_MAP } from './tiles'

// What the pictures of the tool pages share: the screens they are taken on, and how one is taken and written

/** A screen: its name in the file, the window and the pixels per CSS pixel */
export const SCREENS = [
  { screen: 'wide', viewport: { width: 1100, height: 1200 }, scale: 1 },
  { screen: 'narrow', viewport: { width: 390, height: 1100 }, scale: 2 },
]

async function save(page: Page, tool: string, name: string, png: Buffer) {
  // the browser encodes the WebP, so that no image library is needed
  const encoder = await page.context().newPage()
  // a map is busy and takes more bytes for the same look
  const webp = await encoder.evaluate(async ({ data, quality }) => {
    const image = new Image()
    image.src = `data:image/png;base64,${data}`
    await image.decode()
    const canvas = document.createElement('canvas')
    canvas.width = image.width
    canvas.height = image.height
    canvas.getContext('2d')!.drawImage(image, 0, 0)
    return { url: canvas.toDataURL('image/webp', quality), width: image.width, height: image.height }
  }, { data: png.toString('base64'), quality: name.startsWith('map-') ? 0.75 : 0.82 })
  await encoder.close()
  const bytes = Buffer.from(webp.url.split(',')[1]!, 'base64')
  // a map of stand-in tiles is for the eye of whoever works on the pictures: the page keeps the one with the real map
  const standIn = name.startsWith('map-') && !REAL_MAP
  const folder = standIn ? join(process.cwd(), 'test-results', 'stand-in-maps', tool) : join(process.cwd(), 'public', 'shots', tool)
  mkdirSync(folder, { recursive: true })
  writeFileSync(join(folder, `${name}.webp`), bytes)
  process.stdout.write(`${name}.webp ${webp.width}x${webp.height} ${bytes.length} bytes\n`)
}

interface Clip { x: number, y: number, width: number, height: number }

export async function shot(page: Page, tool: string, name: string, clip: Clip) {
  await save(page, tool, name, await page.screenshot({ animations: 'disabled', caret: 'hide', clip }))
}

/** The part of the window from the top of `from` to the bottom of `to`, in the width of `from` */
export async function between(from: Locator, to: Locator, below = 0): Promise<Clip> {
  const [first, last] = [(await from.boundingBox())!, (await to.boundingBox())!]
  return { x: first.x, y: first.y, width: first.width, height: last.y + last.height + below - first.y }
}

/** `clip` with the page's ground around it, for a part of a card that has no frame of its own */
export const padded = (clip: Clip, by = 16): Clip => ({ x: clip.x - by, y: clip.y - by, width: clip.width + 2 * by, height: clip.height + 2 * by })

/** What a page needs before a picture: its answers in, its fonts drawn and the pointer out of the way */
export async function rendered(page: Page, backend: { idle: () => Promise<void> }) {
  await backend.idle()
  await page.evaluate(() => document.fonts.ready.then(() => {}))
  await page.mouse.move(0, 0)
  await page.waitForTimeout(800)
}

/** Scrolls until `element` is `gap` below the top of the window. Down to below it and up again: a phone's header hides on the way down */
export async function under(element: Locator, gap: number) {
  const to = (by: number) => element.evaluate((element, by) => window.scrollBy(0, element.getBoundingClientRect().top - by), by)
  await to(0)
  await element.page().waitForTimeout(400)
  await to(gap)
  await element.page().waitForTimeout(600)
}

/** The bottom edge of an element in the window: where a picture that goes down to it ends */
export async function bottomOf(element: Locator) {
  const box = (await element.boundingBox())!
  return box.y + box.height
}

/** Both themes on both screens: `body` takes the pictures of one of them */
export function eachScreen(body: (screen: { theme: string, screen: string, viewport: { width: number, height: number } }) => void) {
  for (const theme of ['light', 'dark'] as const) {
    for (const { screen, viewport, scale } of SCREENS) {
      test.describe(`${screen} ${theme}`, () => {
        test.use({ viewport, deviceScaleFactor: scale, colorScheme: theme, reducedMotion: 'reduce', locale: 'en-GB', timezoneId: 'UTC' })
        body({ theme, screen, viewport })
      })
    }
  }
}
