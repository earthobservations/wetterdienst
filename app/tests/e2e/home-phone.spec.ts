import { expect, test } from '@playwright/test'
import { gotoWaitsForHydration } from './hydration'

// GH-4876: on a phone the questions come before the tools, two tiles to a row, and only the tools that are seen are there
// to a reader and the keyboard (the order in the page is held by `tests/nuxt/pages/index.test.ts`); a computer keeps the
// tools beside the sentence. Both are in the page, and CSS shows one of them.
gotoWaitsForHydration(test)

test.describe('the home page on a phone', () => {
  test.use({ viewport: { width: 320, height: 700 }, hasTouch: true })

  test('asks first, then offers the tools two to a row', async ({ page }) => {
    await page.goto('/')
    await expect(page.locator('.home-tasks')).toBeHidden()
    const tools = page.locator('.home-phone-tools')
    await expect(tools).toBeVisible()
    // one link to each tool for a reader and the keyboard, not two
    await expect(page.getByRole('main').getByRole('link', { name: 'Station map' })).toHaveCount(1)
    await expect(page.locator('.stat-value').filter({ visible: true })).toHaveCount(4)

    const ask = (await page.locator('.home-ask').boundingBox())!
    expect((await tools.boundingBox())!.y).toBeGreaterThanOrEqual(ask.y + ask.height)
    const boxes = await tools.locator('a').evaluateAll(links => links.map(link => link.getBoundingClientRect().toJSON()))
    expect(boxes).toHaveLength(10)
    expect(boxes[1]!.y).toBe(boxes[0]!.y)
    expect(boxes[2]!.y).toBeGreaterThan(boxes[0]!.y)
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBe(0)
  })
})

test.describe('the home page on a tablet', () => {
  test.use({ viewport: { width: 768, height: 1024 } })

  test('has the tools once, before the questions', async ({ page }) => {
    await page.goto('/')
    await expect(page.locator('.home-phone-tools')).toBeHidden()
    const tools = (await page.locator('.home-tasks').boundingBox())!
    expect((await page.locator('.home-ask').boundingBox())!.y).toBeGreaterThan(tools.y)
    await expect(page.locator('.stat-value').filter({ visible: true })).toHaveCount(4)
  })
})
