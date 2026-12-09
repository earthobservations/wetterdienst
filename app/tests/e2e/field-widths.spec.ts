import type { Locator, Page } from '@playwright/test'
import { expect, test } from '@playwright/test'
import { mockBackend } from './accessibility/mock-backend'
import { gotoWaitsForHydration } from './hydration'

// The selection fields of the tools are as wide as the content of their card (GH-4698): the Data card of the Explorer and of the
// Station history had its fields inside a `UContainer`, a page-level box with its own side padding (16 px, 24 px from 640 px, 32 px from 1024 px), on
// top of the card's, so they were narrower than those of the Forecast and the Climate stripes. The API is answered by the mock
// backend, so the spec needs nothing but the app.

// the server's page is on the screen before the script has taken it over (GH-4668): `goto` returns when it has
gotoWaitsForHydration(test)

/**
 * The width of a field and of the content of the card that holds it (the card's body without its padding), and the distance of the
 * field's edges from the content's. The card is the nearest `UCard` body above the field.
 *
 * @param field The selection field
 */
function measure(field: Locator) {
  return field.evaluate((element) => {
    const body = element.closest<HTMLElement>('[data-slot="body"]')
    if (!body)
      throw new Error('the field is not inside the body of a card')
    const style = getComputedStyle(body)
    const box = body.getBoundingClientRect()
    const field = element.getBoundingClientRect()
    const left = box.left + Number.parseFloat(style.paddingLeft)
    const right = box.right - Number.parseFloat(style.paddingRight)
    return { contentWidth: right - left, fieldWidth: field.width, leftInset: field.left - left, rightInset: right - field.right }
  })
}

const TOOLS = [
  { name: 'Forecast', path: '/meteogram', field: (page: Page) => page.getByTestId('station-picker').getByRole('combobox').or(page.getByTestId('station-picker').locator('button[aria-haspopup="listbox"]')) },
  { name: 'Climate stripes', path: '/stripes?kind=temperature', field: (page: Page) => page.getByTestId('stripes-source') },
  { name: 'Explorer', path: '/explorer', field: (page: Page) => page.getByRole('combobox', { name: 'Provider' }) },
  { name: 'Station history', path: '/history', field: (page: Page) => page.getByRole('combobox', { name: 'Provider' }) },
]

for (const viewport of [{ name: 'phone', width: 390, height: 900 }, { name: 'tablet', width: 800, height: 900 }, { name: 'desktop', width: 1280, height: 900 }]) {
  test.describe(`at ${viewport.name} width (${viewport.width} px)`, () => {
    test.use({ viewport })

    for (const tool of TOOLS) {
      test(`${tool.name}: a selection field fills the content of its card`, async ({ page, baseURL }) => {
        await mockBackend(page, baseURL!)
        // the station picker opens as a search, not as a map
        await page.addInitScript(() => localStorage.setItem('wd-station-picker', JSON.stringify({ forecast: 'list', stripes: 'list' })))
        await page.goto(tool.path)
        const field = tool.field(page).first()
        await expect(field).toBeVisible({ timeout: 30_000 })
        const { contentWidth, fieldWidth, leftInset, rightInset } = await measure(field)
        expect(contentWidth).toBeGreaterThan(200)
        expect(Math.abs(fieldWidth - contentWidth), `field ${fieldWidth} px of ${contentWidth} px`).toBeLessThanOrEqual(1)
        expect(Math.abs(leftInset)).toBeLessThanOrEqual(1)
        expect(Math.abs(rightInset)).toBeLessThanOrEqual(1)
      })
    }
  })
}
