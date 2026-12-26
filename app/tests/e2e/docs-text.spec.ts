import { expect, test } from '@playwright/test'
import { mockBackend } from './accessibility/mock-backend'
import { gotoWaitsForHydration } from './hydration'

// What a page of the documentation shows of its own text, where only the drawn page can tell

gotoWaitsForHydration(test)

test.beforeEach(async ({ page, baseURL }) => {
  await mockBackend(page, baseURL!)
})

test('keeps the space between two words that a line of the source ends between (GH-5100)', async ({ page }) => {
  await page.goto('/docs/changelog')
  const prose = page.locator('.docs-prose')
  await expect(prose).toContainText(/\(dwd mosmix, noaa ghcn\)/)
  // no two words of code that touch
  expect(await prose.locator('code + code').evaluateAll(all => all.filter((code) => {
    const before = code.previousSibling
    return before instanceof Element && before.tagName === 'CODE'
  }).length)).toBe(0)
})

test('shows the paragraphs of a callout apart (GH-5109)', async ({ page }) => {
  await page.goto('/docs/data/provider/dwd/road/15_minutes')
  const callout = page.locator('.docs-callout', { hasText: 'Where the model spells a unit' })
  const second = callout.locator('> div', { hasText: 'Where the model spells a unit' })
  await expect(second).toHaveCSS('display', 'block')
  const [first, next] = await second.evaluate((block) => {
    const range = document.createRange()
    range.setStartBefore(block.parentElement!.firstChild!)
    range.setEndBefore(block)
    return [range.getBoundingClientRect().bottom, block.getBoundingClientRect().top]
  })
  expect(next! - first!).toBeGreaterThan(4)
})

test('keeps the space between two words in the first paragraph of a callout (GH-5100)', async ({ page }) => {
  await page.goto('/docs/usage/python-api/select')
  await expect(page.locator('.docs-callout', { hasText: 'The rank applies' })).toContainText('while reading. filter_by_rank')
})

test('prints no folded "On this page" bar (GH-5101)', async ({ page }) => {
  await page.setViewportSize({ width: 794, height: 1000 })
  await page.goto('/docs/usage/settings')
  await expect(page.locator('.docs-toc')).toBeVisible()
  await page.emulateMedia({ media: 'print' })
  await expect(page.locator('.docs-toc')).toBeHidden()
})

for (const width of [1440, 390]) {
  test(`cuts no description on the cards of the previous and next page, at ${width} px (GH-5123)`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 })
    await page.goto('/docs/data/plausibility')
    const descriptions = page.locator('[data-slot="linkDescription"]')
    await expect(descriptions).toHaveCount(2)
    expect(await descriptions.evaluateAll(all => all.filter(text => text.scrollHeight > text.clientHeight + 1).length)).toBe(0)
    for (const text of await descriptions.allTextContents())
      expect(text.trim()).toMatch(/[.!?:…]$/)
  })
}
