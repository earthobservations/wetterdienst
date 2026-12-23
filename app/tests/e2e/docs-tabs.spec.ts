import type { Page } from '@playwright/test'
import { expect, test } from '@playwright/test'
import { gotoWaitsForHydration } from './hydration'

// The variants of an example as tabs, the example beside the text of an endpoint and the home of the documentation (GH-5029).

gotoWaitsForHydration(test)

test.use({ viewport: { width: 1280, height: 900 } })

const VALUES = '/docs/usage/restapi/values'
const tab = (page: Page, name: string) => page.getByRole('tab', { name, exact: true }).first()
/** The variants of the first block of the page that are shown, by name */
const shown = (page: Page) => page.locator('.docs-tabs-block').first().locator('.docs-tabpanel:visible').evaluateAll(panels => panels.map(panel => panel.getAttribute('data-tab')))

test('the first variant is shown until one is chosen, which is kept from page to page', async ({ page }) => {
  await page.goto('/docs')
  expect(await shown(page)).toEqual(['python'])
  await expect(tab(page, 'Python')).toHaveAttribute('aria-selected', 'true')
  expect(await page.evaluate(() => localStorage.getItem('wd-docs-tab'))).toBeNull()

  await tab(page, 'MCP').click()
  await expect(tab(page, 'MCP')).toHaveAttribute('aria-selected', 'true')
  expect(await shown(page)).toEqual(['mcp'])

  // a load of another page has it from the start, and its own order does not say otherwise
  await page.goto(VALUES)
  await expect(tab(page, 'MCP')).toHaveAttribute('aria-selected', 'true')
  expect(await shown(page)).toEqual(['mcp'])
})

test('the choice is shown before the app has taken the page over, by the script of the head', async ({ context }) => {
  await context.addInitScript(() => localStorage.setItem('wd-docs-tab', 'rest'))
  // no script of the app: what is left is the server's page, its styles and the script in its head
  // (a page of the context, not the test's: there is no hydration to wait for)
  const page = await context.newPage()
  await page.route('**/_nuxt/**/*.js', route => route.abort())
  await page.goto('/docs', { waitUntil: 'domcontentloaded' })

  await expect(page.locator('.docs-tabpanel[data-tab="rest"]').first()).toBeVisible()
  await expect(page.locator('.docs-tabpanel[data-tab="python"]').first()).toBeHidden()
})

test('the tabs are one stop of the keyboard, where the arrows, Home and End choose', async ({ page }) => {
  await page.goto(VALUES)
  await tab(page, 'REST').focus()
  await page.keyboard.press('ArrowRight')
  await expect(tab(page, 'Python')).toBeFocused()
  await expect(tab(page, 'Python')).toHaveAttribute('aria-selected', 'true')
  await page.keyboard.press('End')
  await expect(tab(page, 'MCP')).toBeFocused()
  await page.keyboard.press('ArrowRight')
  await expect(tab(page, 'REST')).toBeFocused()
  await page.keyboard.press('ArrowLeft')
  await expect(tab(page, 'MCP')).toBeFocused()
  await page.keyboard.press('Home')
  await expect(tab(page, 'REST')).toBeFocused()
  // the next stop is the variant that is shown, named by its tab
  await page.keyboard.press('Tab')
  await expect(page.getByRole('tabpanel', { name: 'REST' })).toBeFocused()
})

test('a choice a block does not have leaves it at its first variant', async ({ page, context }) => {
  await context.addInitScript(() => localStorage.setItem('wd-docs-tab', 'nothing'))
  await page.goto(VALUES)
  expect(await shown(page)).toEqual(['rest'])
})

test('without scripts every variant is shown, under its label', async ({ browser, baseURL }) => {
  // a context of its own, whose pages wait for no hydration
  const context = await browser.newContext({ javaScriptEnabled: false, baseURL })
  const page = await context.newPage()
  await page.goto('/docs')

  await expect(page.locator('.docs-tabbar')).toBeHidden()
  for (const label of ['Python', 'Command line', 'REST', 'MCP'])
    await expect(page.locator('.docs-tabpanel > p:first-child', { hasText: label }).first()).toBeVisible()
  await expect(page.locator('.docs-tabpanel:visible')).toHaveCount(4)
  await context.close()
})

test('every variant is printed', async ({ page }) => {
  await page.goto('/docs')
  await page.emulateMedia({ media: 'print' })
  await expect(page.locator('.docs-tabbar')).toBeHidden()
  await expect(page.locator('.docs-tabpanel:visible')).toHaveCount(4)
})

test('the example of an endpoint stands beside the text on a wide screen and in it below that', async ({ page }) => {
  await page.goto(VALUES)
  const example = page.locator('.docs-example')
  const text = page.locator('.docs-parameters').first()
  const beside = async () => (await example.boundingBox())!.x > (await text.boundingBox())!.x + (await text.boundingBox())!.width

  expect(await beside()).toBe(true)
  await expect(page.locator('.docs-toc')).toBeHidden()
  // it stays in view as the parameters are read
  await page.mouse.wheel(0, 2000)
  await expect(tab(page, 'REST')).toBeInViewport()

  await page.setViewportSize({ width: 1024, height: 900 })
  expect(await beside()).toBe(false)
  await expect(page.locator('.docs-toc')).toBeVisible()
})

for (const width of [1440, 1024, 390, 320]) {
  test(`the home, the Quickstart and Get values do not scroll sideways at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 })
    for (const path of ['/docs', '/docs/usage/quickstart', VALUES]) {
      await page.goto(path)
      const tabs = page.getByRole('tab')
      for (let at = 0; at < await tabs.count(); at++) {
        await tabs.nth(at).click()
        // (the home's stripes are as wide as the window and are clipped there)
        expect(await page.evaluate(() => {
          window.scrollTo(1000, window.scrollY)
          return window.scrollX
        }), path).toBe(0)
      }
    }
  })
}

test('an old link to a heading the home or the Quickstart no longer has leads to what says it now', async ({ page }) => {
  await page.goto('/docs#do-something')
  await expect(page.locator('#common-tasks')).toBeInViewport()
  await page.goto('/docs/usage/quickstart#the-same-request-on-the-command-line')
  await expect(page.locator('#your-first-request')).toBeInViewport()
})
