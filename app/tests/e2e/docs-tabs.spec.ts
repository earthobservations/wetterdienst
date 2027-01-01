import type { Page } from '@playwright/test'
import { expect, test } from '@playwright/test'
import { stubDocsPicture } from './docs-picture'
import { gotoWaitsForHydration } from './hydration'

// The variants of an example as tabs, the example beside the text of an endpoint and the home of the documentation (GH-5029).

gotoWaitsForHydration(test)
test.beforeEach(({ page }) => stubDocsPicture(page))

test.use({ viewport: { width: 1280, height: 900 } })

const VALUES = '/docs/usage/restapi/values'
/** The pages of one endpoint each */
const ENDPOINTS = [VALUES, ...['stations', 'history', 'station-ids', 'interpolate', 'summarize', 'statistics', 'choose-the-rows', 'providers', 'coverage', 'glossary', 'issues', 'alerts', 'storm-cells', 'kostra', 'server'].map(page => `/docs/usage/restapi/${page}`)]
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
  await stubDocsPicture(page)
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

// one test a page, as below: the home, the Quickstart and Get values
for (const width of [1440, 1024, 390, 320]) {
  for (const path of ['/docs', '/docs/usage/quickstart', VALUES]) {
    test(`${path} does not scroll sideways at ${width} px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 })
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
    })
  }
}

test('an old link to a heading the home or the Quickstart no longer has leads to what says it now', async ({ page }) => {
  await page.goto('/docs#do-something')
  await expect(page.locator('#common-tasks')).toBeInViewport()
  await page.goto('/docs/usage/quickstart#the-same-request-on-the-command-line')
  await expect(page.locator('#the-same-without-python')).toBeInViewport()
})

// a phone, and the two widths of a window at which the example has a column of its own. One test a page: a single test that opens them all one after another
// has its time limit spent on the number of the pages, which grows
for (const width of [390, 1280, 1440]) {
  for (const path of ['/docs', '/docs/usage/quickstart', ...ENDPOINTS]) {
    test(`no line of the examples of ${path} is cut off at ${width} px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 })
      await page.goto(path)
      const block = page.locator('.docs-tabs-block').first()
      for (let at = 0; at < await block.getByRole('tab').count(); at++) {
        await block.getByRole('tab').nth(at).click()
        // every code block shown, those outside the tabs in the example's column among them: all of its width is in sight
        const cut = await page.locator('.docs-prose pre:visible').evaluateAll(blocks => blocks
          // a recorded output scrolls on purpose (`docs-look.spec.ts`)
          .filter(pre => !pre.closest('.docs-output') && pre.scrollWidth > pre.clientWidth + 1)
          .map(pre => pre.textContent!.slice(0, 60)))
        expect(cut, path).toEqual([])
      }
    })
  }
}

test('the copy button gives the lines as they were written, however they are wrapped', async ({ page, context }) => {
  await context.addInitScript(() => {
    const write = async ([item]: ClipboardItem[]) => {
      const written = await item!.getType('text/plain');
      (window as unknown as { copied: string }).copied = await written.text()
    }
    Object.defineProperty(navigator, 'clipboard', { value: { write } })
    Object.defineProperty(navigator, 'permissions', { value: { query: async () => ({ state: 'granted', addEventListener() {} }) } })
  })
  await page.setViewportSize({ width: 390, height: 900 })
  await page.goto(VALUES)
  await page.locator('.docs-tabs-block').first().getByRole('button', { name: 'Copy code to clipboard' }).first().click()
  await expect.poll(() => page.evaluate(() => (window as unknown as { copied?: string }).copied)).toContain('\n  -d "parameters=daily/climate_summary/precipitation_amount" \\\n')
})

test('"On this page" is above the text where the example has taken its place', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto(VALUES)
  const list = page.getByTestId('docs-toc-inline')
  await expect(list.getByRole('link', { name: 'Limits' })).toBeHidden()
  await list.getByText('On this page').click()
  await list.getByRole('link', { name: 'Limits' }).click()
  await expect(page).toHaveURL(/#limits$/)
  await expect(page.locator('#limits')).toBeInViewport()

  // below that width the list beside the text is back
  await page.setViewportSize({ width: 1024, height: 900 })
  await expect(list).toBeHidden()
})

test('on the home the question over the tabs starts level with the headline\'s column, not centred against the code', async ({ page }) => {
  await page.goto('/docs')
  const top = async (selector: string) => (await page.locator(selector).first().boundingBox())!.y
  expect(Math.abs(await top('.docs-intro') - await top('.docs-demo > p'))).toBeLessThanOrEqual(1)
})
