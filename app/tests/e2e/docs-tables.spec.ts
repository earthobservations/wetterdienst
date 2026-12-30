import type { Page } from '@playwright/test'
import { expect, test } from '@playwright/test'
import { gotoWaitsForHydration } from './hydration'

// A table of the documentation that is wider than its column scrolls sideways in its own box, which the keyboard reaches and scrolls
// (GH-5037, GH-5058); a table that fits is no stop of it.

gotoWaitsForHydration(test)

// a page with its tables written by hand, wide ones both open and folded: these tests run on a build without the generated
// pages (`poe docs:generate`), where the parameter tables of the provider pages are not there
const PAGE = '/docs/usage/restapi/choose-the-rows'

/** For every table of the page that is shown (a closed block's is measured when it is opened): whether its box scrolls, and whether it is a named stop of the keyboard */
function boxes(page: Page) {
  return page.locator('.docs-prose table').evaluateAll(tables => tables
    .map(table => table.parentElement!)
    .filter(box => box.clientWidth > 0 && !box.closest('details:not([open])'))
    .map(box => ({ scrolls: box.scrollWidth > box.clientWidth + 1, stop: box.getAttribute('tabindex') === '0', name: box.getAttribute('aria-label') })))
}

/** Holds every box to it: a stop of the keyboard with a name where it scrolls, none where it does not */
async function expectStopsWhereScrolling(page: Page) {
  await expect.poll(async () => (await boxes(page)).filter(box => box.scrolls !== box.stop || box.stop !== !!box.name)).toEqual([])
}

test('a wide table is a named stop of the keyboard, and the arrows scroll it', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 640 })
  await page.goto(PAGE)
  const table = page.locator('.docs-prose [role="group"][aria-label^="Table: "]').first()
  await expect(table).toBeVisible()
  await expectStopsWhereScrolling(page)
  // the stop before it, then Tab: the box itself takes the focus
  await table.evaluate((box) => {
    const stops = [...document.querySelectorAll<HTMLElement>('a[href], button, summary, [tabindex="0"]')].filter(stop => stop.getClientRects().length)
    stops[stops.indexOf(box as HTMLElement) - 1]!.focus()
  })
  await page.keyboard.press('Tab')
  await expect(table).toBeFocused()
  await page.keyboard.press('ArrowRight')
  await expect.poll(() => table.evaluate(box => box.scrollLeft)).toBeGreaterThan(0)
})

test('follows the width of the window', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto(PAGE)
  await expectStopsWhereScrolling(page)
  const wide = (await boxes(page)).filter(box => box.stop).length
  await page.setViewportSize({ width: 320, height: 640 })
  await expectStopsWhereScrolling(page)
  expect((await boxes(page)).filter(box => box.stop).length).toBeGreaterThan(wide)
  // the tables of the closed blocks are held to it once they are opened
  const open = (to: boolean) => page.locator('.docs-prose details').evaluateAll((folds, to) => folds.forEach(fold => (fold as HTMLDetailsElement).open = to), to)
  await open(true)
  await expectStopsWhereScrolling(page)
  await open(false)
  await page.setViewportSize({ width: 1440, height: 900 })
  await expectStopsWhereScrolling(page)
  await expect.poll(async () => (await boxes(page)).filter(box => box.stop).length).toBe(wide)
})
