import type { Page } from '@playwright/test'
import { expect, test } from '@playwright/test'
import { mockBackend } from './accessibility/mock-backend'
import { gotoWaitsForHydration } from './hydration'

// Three things of the station picker that only a browser can say (GH-5443): where the focus goes on Undo in a side of the comparison that is folded away, that a map
// made while its side is folded is drawn once opened, and that a press on a marker at the edge of a map picks it.

gotoWaitsForHydration(test)
test.use({ locale: 'en-US' })

const COMPARE = '/compare?side=dwd/observation/03379&side=dwd/observation/01975'

test.describe('the comparison on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 } })

  test('keeps the focus on the page where a removal is undone in a folded side', async ({ page, baseURL }) => {
    await mockBackend(page, baseURL!)
    await page.addInitScript(() => {
      const town = (id: string, name: string) => ({ id, kind: 'town', name, region: 'Bayern, Germany', latitude: 47.761, longitude: 11.5596 })
      localStorage.setItem('wd-places', JSON.stringify({ v: 1, default: null, places: [town('p1', 'Bad Tölz'), town('p2', 'Lenggries')] }))
    })
    await page.goto(COMPARE)
    const side = page.getByTestId('compare-side-b')
    await side.getByTestId('compare-change-b').click()
    await side.getByTestId('saved-places-manage').click()
    await side.getByTestId('saved-places-panel').locator('[data-saved-action="remove"]').first().click()
    await side.getByTestId('compare-done-b').click()

    await page.getByRole('button', { name: 'Undo', exact: true }).focus()
    await page.keyboard.press('Enter')
    await expect(side.getByTestId('compare-change-b')).toBeFocused()
  })

  test('draws the remembered map of a side that was folded, once it is opened', async ({ page, baseURL }) => {
    await mockBackend(page, baseURL!)
    await page.addInitScript(() => localStorage.setItem('wd-station-picker', JSON.stringify({ compare: 'map' })))
    await page.goto(COMPARE)
    const side = page.getByTestId('compare-side-b')
    // the map is made while the side is folded
    await expect(side.locator('.leaflet-container')).toBeAttached({ timeout: 30_000 })
    await side.getByTestId('compare-change-b').click()
    await expect(side.locator('.leaflet-marker-icon').first()).toBeVisible()
    expect(await side.locator('.leaflet-tile').count()).toBeGreaterThan(1)
  })
})

/** Drags the map until the marker stands 4 px from its left edge, at half its height */
async function toTheEdge(page: Page) {
  const map = page.getByTestId('station-picker').locator('.leaflet-container')
  await expect(map).toBeVisible({ timeout: 30_000 })
  const marker = map.locator('img.leaflet-marker-icon:not(.wd-marker-selected)').first()
  await expect(marker).toBeVisible()
  await map.scrollIntoViewIfNeeded()
  const box = (await map.boundingBox())!
  // in strokes: a pointer held by a press stops at the edge of the window in Firefox, so one drag moves the map by no
  // more than its way from where it is held to there
  const hold = { x: box.x + box.width / 2, y: box.y + 60 }
  for (let stroke = 0; stroke < 3; stroke++) {
    const from = (await marker.boundingBox())!
    if (from.x - box.x < 12)
      break
    await page.mouse.move(hold.x, hold.y)
    await page.mouse.down()
    await page.mouse.move(Math.max(2, hold.x + box.x + 4 - from.x), hold.y + box.y + box.height / 2 - from.y, { steps: 10 })
    await page.waitForTimeout(300)
    await page.mouse.up()
    await page.waitForTimeout(500)
  }
  const at = (await marker.boundingBox())!
  expect(at.x - box.x).toBeLessThan(12)
  return { x: at.x + at.width / 2, y: at.y + at.height / 2 }
}

for (const input of ['mouse', 'touch'] as const) {
  test.describe(`a marker at the edge of the map, by ${input}`, () => {
    test.use({ viewport: { width: 390, height: 1200 }, hasTouch: input === 'touch' })

    test('is picked by one press', async ({ page, baseURL }) => {
      await mockBackend(page, baseURL!)
      await page.addInitScript(() => localStorage.setItem('wd-station-picker', JSON.stringify({ forecast: 'map' })))
      await page.goto('/meteogram?station=10384')
      // the picker is folded into the line of the station shown (GH-4877)
      await page.getByTestId('forecast-station-change').click()
      const at = await toTheEdge(page)
      if (input === 'touch')
        await page.touchscreen.tap(at.x, at.y)
      else
        await page.mouse.click(at.x, at.y)
      await expect(page).toHaveURL(/station=10147/)
    })
  })
}
