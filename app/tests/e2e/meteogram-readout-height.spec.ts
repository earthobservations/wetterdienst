import type { BrowserContext, Page } from '@playwright/test'
import { expect, test } from '@playwright/test'
import { localeOf } from '../../shared/utils/locales'
import { mockBackend } from './accessibility/mock-backend'
import { gotoWaitsForHydration } from './hydration'

// The hover readout of a chart of few panels (GH-4761): the readout stood at the top of the panels and was as high as its rows need, and the
// strip that holds the chart clips what is below it, so that the chart of the cloud panel alone (166 px, 82 px of them under the readout's top)
// lost the last rows of a readout of four rows, the time and the weather. At a phone's width a label that wraps (GH-4757) adds a line each, so
// the middle of the panels (temperature and cloud in German: 252 px under the top) could clip too.

gotoWaitsForHydration(test)

interface Case { name: string, panels: string, language: string, width: number }
const CASES: Case[] = [
  { name: 'the cloud panel alone at 1280 px', panels: 'cloud', language: 'en', width: 1280 },
  { name: 'the cloud panel alone at 320 px', panels: 'cloud', language: 'en', width: 320 },
  { name: 'the cloud panel alone at 320 px in German', panels: 'cloud', language: 'de', width: 320 },
  { name: 'temperature and cloud at 320 px in German', panels: 'temp,cloud', language: 'de', width: 320 },
]

const readout = (page: Page) => page.getByTestId('meteogram-readout')

/** Opens the chart with the panels, in the language, and has the keys put the readout on its first hour */
async function open(page: Page, baseURL: string, context: BrowserContext, entry: Case) {
  await context.addCookies([{ name: 'wd_lang_pick', value: entry.language, url: baseURL }])
  await page.setViewportSize({ width: entry.width, height: 844 })
  const backend = await mockBackend(page, baseURL)
  await page.goto(`/meteogram?station=Z914&view=chart&panels=${entry.panels}`)
  await expect(page.locator('html')).toHaveAttribute('lang', localeOf(entry.language as Parameters<typeof localeOf>[0]).tag)
  await expect(page.locator('.mg-canvas[data-drawn="true"]')).toBeVisible({ timeout: 60_000 })
  await page.locator('.mg-stage').focus()
  await page.keyboard.press('ArrowRight')
  await expect(readout(page)).toBeVisible()
  return backend
}

/** What of the readout is in the chart's strip, as the browser lays it out, after the readout's own scroll has brought each row in */
async function measure(page: Page) {
  // the readout is put at its place from its measured height, which the browser reports after a layout: two frames, and what is measured is settled
  await page.evaluate(() => new Promise<void>(done => requestAnimationFrame(() => requestAnimationFrame(() => done()))))
  return await readout(page).evaluate((box) => {
    const scroller = document.querySelector('.mg-scroller')!.getBoundingClientRect()
    const rows = box.querySelector<HTMLElement>('.mg-rows')!
    const inside = (rect: DOMRect, within: DOMRect) => rect.top >= within.top - 0.5 && rect.bottom <= within.bottom + 0.5
    const boxRect = box.getBoundingClientRect()
    // what the reader sees without a scroll: the time and the weather, and the close button
    const head = [box.querySelector('.mg-close')!, ...box.querySelectorAll('.font-semibold, .text-muted')].map(el => inside(el.getBoundingClientRect(), boxRect))
    const scrolls = rows.scrollHeight > rows.clientHeight + 1
    const cells = [...rows.querySelectorAll('dt, dd')].map((cell) => {
      // a row that the readout's scroll brings in is reached: it is in the readout's own box, and that is in the chart
      // by the rows' own scroll: `scrollIntoView` would scroll the chart's strip and the page as well
      if (scrolls) {
        const now = cell.getBoundingClientRect()
        const view = rows.getBoundingClientRect()
        rows.scrollTop += now.bottom > view.bottom ? now.bottom - view.bottom : Math.min(0, now.top - view.top)
      }
      const rect = cell.getBoundingClientRect()
      return { text: cell.textContent?.trim() ?? '', inBox: inside(rect, rows.getBoundingClientRect()), inChart: inside(rect, scroller) }
    })
    return {
      box: { left: boxRect.left, right: boxRect.right, top: boxRect.top, bottom: boxRect.bottom },
      scroller: { top: scroller.top, bottom: scroller.bottom },
      view: document.documentElement.clientWidth,
      head,
      scrolls,
      focusable: rows.tabIndex >= 0,
      cells,
    }
  })
}

for (const entry of CASES) {
  test(`${entry.name}: the whole readout is in the chart`, async ({ page, baseURL, context }) => {
    const backend = await open(page, baseURL!, context, entry)
    // the readout of the cloud panel has rows; a readout of none would pass everything below
    const labels = await readout(page).locator('dt').allTextContents()
    expect(labels.length, `rows: ${labels.join(' | ')}`).toBeGreaterThanOrEqual(3)
    const found = await measure(page)
    // the readout is in the chart's strip and in the page
    expect(found.box.bottom, 'the readout reaches below the chart').toBeLessThanOrEqual(found.scroller.bottom + 0.5)
    expect(found.box.top, 'the readout reaches above the chart').toBeGreaterThanOrEqual(found.scroller.top - 0.5)
    expect(found.box.left).toBeGreaterThanOrEqual(0)
    expect(found.box.right).toBeLessThanOrEqual(found.view)
    // the time, the weather and the close button never scroll away
    expect(found.head, 'the time line or the close button is cut off').not.toContain(false)
    // every row is in the readout and in the chart (after the readout's own scroll, where it has one)
    for (const cell of found.cells) {
      expect(cell.inBox, `${cell.text} is cut off by the readout's box`).toBe(true)
      expect(cell.inChart, `${cell.text} is cut off by the chart`).toBe(true)
    }
    expect(backend.unanswered).toEqual([])
  })
}

// Where no placement helps (larger text, which a visitor's browser may set, makes the rows of the readout taller than the chart is), the
// rows scroll in the readout's box: the time, the weather and the close button stay, and the keys reach the rows.
test('the cloud panel alone with larger text: the rows scroll in the readout, which the keys reach and Escape closes', async ({ page, baseURL, context }) => {
  const backend = await open(page, baseURL!, context, { name: '', panels: 'cloud', language: 'en', width: 1280 })
  // the text of the readout alone, at half as large again (a page whose root text is doubled does not lay out in 320 px, and the chart's own pixels do not grow)
  await page.addStyleTag({ content: '.mg-readout, .mg-readout * { font-size: 20px !important; line-height: 26px !important; }' })
  // the box of the rows is a stop of the keys once the rows are known to scroll
  await expect(readout(page).locator('.mg-rows')).toHaveAttribute('tabindex', '0')
  const found = await measure(page)
  expect(found.scrolls, 'the rows do not scroll, so the text is not large enough to test the scroll').toBe(true)
  // the readout is the chart's height at most, and in it
  expect(found.box.bottom).toBeLessThanOrEqual(found.scroller.bottom + 0.5)
  expect(found.box.top).toBeGreaterThanOrEqual(found.scroller.top - 0.5)
  expect(found.head, 'the time line or the close button is cut off').not.toContain(false)
  for (const cell of found.cells)
    expect(cell.inBox, `${cell.text} cannot be scrolled into the readout`).toBe(true)
  // a key reaches the rows: the close button first, then the rows, which are a labelled group
  expect(found.focusable).toBe(true)
  await page.keyboard.press('Tab')
  await expect(readout(page).locator('.mg-close')).toBeFocused()
  await page.keyboard.press('Tab')
  const rows = readout(page).locator('.mg-rows')
  await expect(rows).toBeFocused()
  await expect(rows).toHaveAttribute('role', 'group')
  // named by the time line, and the list inside keeps its terms and values
  await expect(rows).toHaveAccessibleName(/\d/)
  await expect(rows.locator('dl')).not.toHaveAttribute('role', /.*/)
  await rows.evaluate(el => el.scrollTo({ top: 0 }))
  await page.keyboard.press('ArrowDown')
  await expect.poll(() => rows.evaluate(el => el.scrollTop), 'a key does not scroll the rows').toBeGreaterThan(0)
  // the keys of the chart are not the rows' while they hold the focus: an arrow or a page neither steps the hour nor closes the readout
  const time = await readout(page).locator('.font-semibold').textContent()
  const strip = await page.getByTestId('meteogram-scroller').evaluate(el => el.scrollLeft)
  await page.keyboard.press('ArrowRight')
  await page.keyboard.press('PageDown')
  await expect(rows).toBeFocused()
  // nor does it scroll the strip that holds the chart
  expect(await page.getByTestId('meteogram-scroller').evaluate(el => el.scrollLeft)).toBe(strip)
  expect(await readout(page).locator('.font-semibold').textContent()).toBe(time)
  // the readout stays while the focus is in it, and Escape closes it and gives the focus back to the chart
  await expect(readout(page)).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(readout(page)).toHaveCount(0)
  await expect(page.locator('.mg-stage')).toBeFocused()
  expect(backend.unanswered).toEqual([])
})
