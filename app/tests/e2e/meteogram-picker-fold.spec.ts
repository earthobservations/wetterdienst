import { expect, test } from '@playwright/test'
import { mockBackend } from './accessibility/mock-backend'
import { gotoWaitsForHydration } from './hydration'

// The Forecast's picker folds into one line once a station is shown (GH-4877), and the keyboard focus goes with it: into the search it opens, and back to the line
// after a pick. What only a browser can say: where the focus is once the search's menu has closed, and that a map unfolded has its size.

gotoWaitsForHydration(test)

for (const width of [390, 1280]) {
  test.describe(`at ${width} px`, () => {
    test.use({ viewport: { width, height: 900 } })

    test('opens on Change and folds again after a pick made with the keyboard', async ({ page, baseURL }) => {
      await mockBackend(page, baseURL!)
      await page.addInitScript(() => localStorage.setItem('wd-station-picker', JSON.stringify({ forecast: 'list' })))
      await page.goto('/meteogram?station=10384')
      const line = page.getByTestId('forecast-station-line')
      const change = page.getByTestId('forecast-station-change')
      await expect(line).toBeVisible({ timeout: 30_000 })
      await expect(page.getByTestId('forecast-picker')).toBeHidden()

      await change.focus()
      await page.keyboard.press('Enter')
      const search = page.getByTestId('station-picker').locator('button[aria-haspopup="listbox"]').first()
      await expect(search).toBeFocused()

      await page.keyboard.press('Enter')
      // another station than the one shown, once the list is in
      await expect(page.getByRole('listbox').getByRole('option').first()).toBeVisible()
      await page.keyboard.type('MUENCHEN')
      await expect(page.getByRole('listbox').getByRole('option')).toHaveCount(1)
      await page.keyboard.press('Enter')
      await expect(page.getByTestId('forecast-picker')).toBeHidden()
      await expect(line).toContainText('MUENCHEN-STADT')
      await expect(change).toBeFocused()

      await page.keyboard.press('Enter')
      await expect(search).toBeFocused()
      await expect(change).toHaveText('Done')
      await change.click()
      await expect(page.getByTestId('forecast-picker')).toBeHidden()
      await expect(change).toBeFocused()
    })

    test('shows a remembered map at its size once opened', async ({ page, baseURL }) => {
      await mockBackend(page, baseURL!)
      await page.addInitScript(() => localStorage.setItem('wd-station-picker', JSON.stringify({ forecast: 'map' })))
      await page.goto('/meteogram?station=10384')
      const change = page.getByTestId('forecast-station-change')
      await expect(change).toBeVisible({ timeout: 30_000 })
      await change.click()
      const map = page.getByTestId('forecast-picker').locator('.leaflet-container')
      await expect(map).toBeFocused({ timeout: 30_000 })
      expect((await map.boundingBox())!.width).toBeGreaterThan(200)
      // tiles cover the width of the map, which a map laid out while hidden would not
      await expect.poll(() => page.getByTestId('forecast-picker').locator('.leaflet-tile').count()).toBeGreaterThan(1)
    })

    test('keeps the focus on the page where a removal is undone after the picker is folded', async ({ page, baseURL }) => {
      await mockBackend(page, baseURL!)
      await page.addInitScript(() => {
        const town = (id: string, name: string) => ({ id, kind: 'town', name, region: 'Bayern, Germany', latitude: 47.761, longitude: 11.5596 })
        localStorage.setItem('wd-places', JSON.stringify({ v: 1, default: null, places: [town('p1', 'Bad Tölz'), town('p2', 'Lenggries')] }))
      })
      await page.goto('/meteogram?station=10384')
      const change = page.getByTestId('forecast-station-change')
      await change.click()
      await page.getByTestId('saved-places-manage').click()
      await page.getByTestId('saved-places-panel').locator('[data-saved-action="remove"]').first().click()
      await change.click()
      await expect(page.getByTestId('forecast-picker')).toBeHidden()

      await page.getByRole('button', { name: 'Undo', exact: true }).focus()
      await page.keyboard.press('Enter')
      await expect(page.getByTestId('save-place')).toBeFocused()
    })

    test('takes the focus into a map that is made after Change was pressed', async ({ page, baseURL }) => {
      await mockBackend(page, baseURL!)
      // the list of all stations, which the map waits for, is late
      let release = () => {}
      const held = new Promise<void>((resolve) => {
        release = resolve
      })
      await page.route(/\/api\/stations\?.*all=true/, async (route) => {
        await held
        await route.fallback()
      })
      await page.addInitScript(() => localStorage.setItem('wd-station-picker', JSON.stringify({ forecast: 'map' })))
      await page.goto('/meteogram?station=10384')
      const change = page.getByTestId('forecast-station-change')
      await change.focus()
      await page.keyboard.press('Enter')
      await expect(page.getByTestId('station-picker-mode').getByRole('radio', { checked: true })).toBeFocused()
      release()
      await expect(page.getByTestId('forecast-picker').locator('.leaflet-container')).toBeFocused({ timeout: 30_000 })
    })
  })
}

// A map is picked on by a click that the picker's own wrapper sees too: it has to fold all the same
test('folds after a station is picked on the map', async ({ page, baseURL }) => {
  await mockBackend(page, baseURL!)
  await page.addInitScript(() => localStorage.setItem('wd-station-picker', JSON.stringify({ forecast: 'map' })))
  await page.goto('/meteogram?station=10384')
  const change = page.getByTestId('forecast-station-change')
  await expect(change).toBeVisible({ timeout: 30_000 })
  await change.click()
  const picker = page.getByTestId('forecast-picker')
  await expect(picker.locator('.leaflet-container')).toBeFocused({ timeout: 30_000 })
  // a real click, as a reader's (a dispatched one runs no microtask between the marker's listener and the picker's); the map's attribution, which lies over
  // the marker in this little map, is taken away for it
  await page.addStyleTag({ content: '.leaflet-control-attribution { display: none !important }' })
  const marker = picker.locator('img.leaflet-marker-icon:not(.wd-marker-selected)').first()
  // zoomed out, so that the marker stands away from the edge: Leaflet pans to a marker that takes the focus near it, from under the press
  await picker.getByRole('button', { name: 'Zoom out' }).click()
  await page.waitForTimeout(800)
  await marker.click()
  await expect(page).toHaveURL(/station=10147/)
  await expect(picker).toBeHidden()
  await expect(change).toBeFocused()
})
