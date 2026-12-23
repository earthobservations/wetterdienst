import type { Page } from '@playwright/test'
import { expect, test } from '@playwright/test'
import { gotoWaitsForHydration } from './hydration'

// The keyboard in the documentation (GH-4653, WCAG 2.4.3): the sidebar is the layout's, so a page chosen in it by keyboard does not make the sidebar
// again (the focus would be lost with the link it was on), and the new page's heading takes the focus. Not on the first load, and not for an anchor
// of the page. The sidebar keeps what the reader did to it (the groups opened, where it was scrolled to) from page to page.

// the server's page is on the screen before the script has taken it over (GH-4668): `goto` returns when it has
gotoWaitsForHydration(test)

test.use({ viewport: { width: 1280, height: 900 } })

const SIDEBAR = 'aside [data-testid="docs-sidebar"]'
const heading = (page: Page) => page.getByRole('heading', { level: 1 })

/** Marks the sidebar's element, so that a sidebar that is made again (a new element) is told from the one that was kept */
async function markSidebar(page: Page) {
  await page.locator(SIDEBAR).evaluate((element) => {
    (element as HTMLElement & { keptByTheLayout?: boolean }).keptByTheLayout = true
  })
}
async function sidebarIsMarked(page: Page): Promise<boolean> {
  return page.locator(SIDEBAR).evaluate(element => (element as HTMLElement & { keptByTheLayout?: boolean }).keptByTheLayout === true)
}

test.describe('the focus in the documentation', () => {
  test('is on the heading of the page chosen in the sidebar by keyboard, in the sidebar that was kept', async ({ page }) => {
    await page.goto('/docs')
    const nav = page.locator(SIDEBAR)
    // the first load leaves the focus where the browser has it
    await expect(heading(page)).toHaveText('Wetterdienst')
    await expect(heading(page)).not.toBeFocused()
    await markSidebar(page)

    // the page chosen by Enter on its link: nothing is clicked
    await nav.getByRole('link', { name: 'Guides', exact: true }).focus()
    await page.keyboard.press('Enter')

    await expect(page).toHaveURL(/\/docs\/usage\/quickstart$/)
    await expect(heading(page)).toHaveText('Quickstart')
    await expect(heading(page)).toBeFocused()
    expect(await sidebarIsMarked(page)).toBe(true)
    await expect(nav.getByRole('link', { name: 'Quickstart', exact: true })).toHaveAttribute('aria-current', 'page')

    // and the next page, chosen the same way
    await nav.getByRole('link', { name: 'Concepts', exact: true }).focus()
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(/\/docs\/usage\/concepts$/)
    await expect(heading(page)).toHaveText('Concepts')
    await expect(heading(page)).toBeFocused()
    expect(await sidebarIsMarked(page)).toBe(true)
  })

  test('is on the heading after the back and the forward button, in the same sidebar', async ({ page }) => {
    await page.goto('/docs/usage/quickstart')
    const nav = page.locator(SIDEBAR)
    await markSidebar(page)
    await nav.getByRole('link', { name: 'Concepts', exact: true }).focus()
    await page.keyboard.press('Enter')
    await expect(heading(page)).toHaveText('Concepts')

    await page.goBack()
    await expect(page).toHaveURL(/\/docs\/usage\/quickstart$/)
    await expect(heading(page)).toHaveText('Quickstart')
    await expect(heading(page)).toBeFocused()
    expect(await sidebarIsMarked(page)).toBe(true)
    await expect(nav.getByRole('link', { name: 'Quickstart', exact: true })).toHaveAttribute('aria-current', 'page')

    await page.goForward()
    await expect(page).toHaveURL(/\/docs\/usage\/concepts$/)
    await expect(heading(page)).toHaveText('Concepts')
    await expect(heading(page)).toBeFocused()
    expect(await sidebarIsMarked(page)).toBe(true)
  })

  test('is not moved on the first load of a page, with an anchor or without, nor by a link to an anchor of the page', async ({ page }) => {
    await page.goto('/docs/usage/restapi')
    await expect(heading(page)).toHaveText('REST API')
    await expect(heading(page)).not.toBeFocused()

    // a link of "On this page" is the same page: the anchor's heading takes the focus (`useRevealHash`), not the page's
    await page.getByRole('navigation', { name: 'On this page', exact: true }).getByRole('link').nth(1).click()
    await expect(page).toHaveURL(/\/docs\/usage\/restapi#.+/)
    await expect(heading(page)).not.toBeFocused()

    await page.goto('/docs/usage/restapi#mcp-endpoint')
    await expect(page.locator('#mcp-endpoint')).toBeVisible()
    await expect(heading(page)).not.toBeFocused()
  })

  test('is not moved where an old address is led on to another page on the first load', async ({ page }) => {
    await page.goto('/docs/usage/app#run-your-own')

    await expect(page).toHaveURL(/\/docs\/web-app\/run-your-own$/)
    await expect(heading(page)).toHaveText('Run your own')
    await expect(heading(page)).not.toBeFocused()
    expect(await page.evaluate(() => document.activeElement?.tagName)).toBe('BODY')
  })

  test('is on the heading the link names where a link of the text goes to a heading of another page', async ({ page }) => {
    await page.goto('/docs/usage/troubleshooting')
    await expect(heading(page)).toHaveText('Troubleshooting')
    // a link of the text to an anchor of another page, followed with the keyboard: the link is gone with the page, and the heading it names takes the focus
    const link = page.getByRole('main').getByRole('link', { name: 'Allowed hosts', exact: true })
    await link.focus()
    await page.keyboard.press('Enter')

    await expect(page).toHaveURL(/\/docs\/usage\/restapi#allowed-hosts$/)
    await expect(page.locator('#allowed-hosts')).toBeFocused()
    await expect(heading(page)).not.toBeFocused()
  })

  test('is on the heading where the page was reached by a link of another page, and the sidebar shows it', async ({ page }) => {
    await page.goto('/docs')
    const nav = page.locator(SIDEBAR)

    await page.getByRole('main').getByRole('link', { name: 'Library & API', exact: true }).click()
    await expect(page).toHaveURL(/\/docs\/usage\/quickstart$/)
    await expect(heading(page)).toHaveText('Quickstart')
    await expect(heading(page)).toBeFocused()
    await expect(nav.getByRole('link', { name: 'Quickstart', exact: true })).toHaveAttribute('aria-current', 'page')
  })

  test('is on the heading of a page reached from another page of the app', async ({ page }) => {
    await page.goto('/about')
    await page.locator('footer').getByRole('link', { name: 'Documentation', exact: true }).click()

    await expect(page).toHaveURL(/\/docs$/)
    await expect(heading(page)).toHaveText('Wetterdienst')
    await expect(heading(page)).toBeFocused()
    // it takes the focus by script only: it is no stop of the keyboard
    await expect(heading(page)).toHaveAttribute('tabindex', '-1')
  })

  test('draws no ring on the heading, which is no control', async ({ page }) => {
    await page.goto('/docs/usage/quickstart')
    await page.locator(SIDEBAR).getByRole('link', { name: 'Concepts', exact: true }).focus()
    await page.keyboard.press('Enter')
    await expect(heading(page)).toBeFocused()

    const outline = await heading(page).evaluate(element => getComputedStyle(element).outlineStyle)
    expect(outline).toBe('none')
  })
})

test.describe('the sidebar of the documentation, from page to page', () => {
  test('keeps the place it was scrolled to', async ({ page }) => {
    await page.goto('/docs/data/provider')
    const nav = page.locator(SIDEBAR)
    await markSidebar(page)
    const aside = page.locator('aside').first()
    // the list of the providers is longer than the window, and the reader scrolls it
    await expect.poll(() => aside.evaluate(element => element.scrollHeight - element.clientHeight)).toBeGreaterThan(100)
    await aside.evaluate((element) => {
      element.scrollTop = 120
    })
    const before = await aside.evaluate(element => element.scrollTop)
    expect(before).toBeGreaterThan(50)

    // a link that is in view in it, by keyboard
    const href = await aside.evaluate((element) => {
      const box = element.getBoundingClientRect()
      const link = [...element.querySelectorAll<HTMLAnchorElement>('a[href^="/docs/data/provider/"]')]
        .find(candidate => candidate.getBoundingClientRect().top > Math.max(box.top, 0) + 40 && candidate.getBoundingClientRect().bottom < Math.min(box.bottom, window.innerHeight) - 40)
      return link?.getAttribute('href') ?? null
    })
    expect(href).not.toBeNull()
    await nav.locator(`a[href="${href}"]`).focus()
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(new RegExp(`${href}$`))
    await expect(heading(page)).toBeFocused()

    expect(await sidebarIsMarked(page)).toBe(true)
    // wait out what the sidebar does to put the current link in view (it moves the sidebar only where the link is not seen)
    await page.waitForTimeout(600)
    expect(await aside.evaluate(element => element.scrollTop)).toBe(before)
  })
})

// below 64 rem the side menu is a disclosure of the header (GH-5029)
test.describe('the menu of the documentation on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 } })

  test('is opened from the header, closes by Escape with the focus back, and closes as a page is chosen', async ({ page }) => {
    await page.goto('/docs/usage/quickstart')
    const menu = page.getByTestId('docs-header-menu')
    const button = menu.locator('summary')

    await expect(button).toHaveAccessibleName('Documentation menu')
    await button.focus()
    await page.keyboard.press('Enter')
    await expect(menu.getByRole('link', { name: 'Quickstart', exact: true })).toBeVisible()
    await page.keyboard.press('Tab')
    await page.keyboard.press('Escape')
    await expect(menu.getByRole('link', { name: 'Quickstart', exact: true })).toBeHidden()
    await expect(button).toBeFocused()

    // and after a press on a heading of the panel, which leaves the focus on the body
    await page.keyboard.press('Enter')
    await menu.locator('h2').first().click()
    await page.keyboard.press('Escape')
    await expect(menu).not.toHaveAttribute('open')
    await expect(button).toBeFocused()

    // and by the link of the page shown, which leads nowhere: the focus is not left in the closed panel
    await page.keyboard.press('Enter')
    await menu.getByRole('link', { name: 'Quickstart', exact: true }).focus()
    await page.keyboard.press('Enter')
    await expect(menu).not.toHaveAttribute('open')
    await expect(button).toBeFocused()

    // and the search by its shortcut, over the open menu: it gives the focus back to the link it was opened from
    await page.keyboard.press('Enter')
    await menu.getByRole('link', { name: 'Concepts', exact: true }).focus()
    await page.keyboard.press('ControlOrMeta+k')
    await expect(page.getByRole('combobox')).toBeFocused()
    await page.keyboard.press('Escape')
    await expect(page.getByRole('combobox')).toBeHidden()
    await expect(menu.getByRole('link', { name: 'Concepts', exact: true })).toBeFocused()
    await page.keyboard.press('Escape')
    await expect(menu).not.toHaveAttribute('open')

    // dismissed by a press on its backdrop, the menu is still there for the focus
    await button.focus()
    await page.keyboard.press('Enter')
    await menu.getByRole('link', { name: 'Concepts', exact: true }).focus()
    await page.keyboard.press('ControlOrMeta+k')
    await expect(page.getByRole('combobox')).toBeFocused()
    await page.mouse.click(2, 2)
    await expect(page.getByRole('combobox')).toBeHidden()
    await expect(menu.getByRole('link', { name: 'Concepts', exact: true })).toBeFocused()
    await page.keyboard.press('Escape')

    // an address with a slash at its end is the same page
    await page.goto('/docs/usage/quickstart/')
    await button.focus()
    await page.keyboard.press('Enter')
    await menu.getByRole('link', { name: 'Quickstart', exact: true }).focus()
    await page.keyboard.press('Enter')
    await expect(menu).not.toHaveAttribute('open')
    await expect(button).toBeFocused()

    await page.keyboard.press('Enter')
    await menu.getByRole('link', { name: 'Concepts', exact: true }).focus()
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(/\/docs\/usage\/concepts$/)
    await expect(menu).not.toHaveAttribute('open')
    await expect(heading(page)).toBeFocused()
  })

  test('closes as the focus leaves it, and is in view of the current page each time it opens', async ({ page }) => {
    await page.goto('/docs/data/provider/dwd/observation/daily')
    const menu = page.getByTestId('docs-header-menu')
    const current = menu.getByRole('link', { name: 'daily', exact: true })
    await menu.locator('summary').click()
    await expect(current).toBeInViewport()

    // past its last link, which is what lies under the panel
    await menu.getByRole('link', { name: 'Open the app' }).focus()
    await page.keyboard.press('Tab')
    await expect(menu).not.toHaveAttribute('open')

    await menu.locator('summary').click()
    await menu.locator('.docs-menu-panel').evaluate((panel) => {
      panel.scrollTop = panel.scrollHeight
    })
    await menu.locator('summary').click()
    await menu.locator('summary').click()
    await expect(current).toBeInViewport()
  })

  test('is closed by a window that gets wide, and stays closed as it narrows again', async ({ page }) => {
    await page.goto('/docs/usage/quickstart')
    const menu = page.getByTestId('docs-header-menu')
    await menu.locator('summary').click()
    await expect(menu).toHaveAttribute('open')

    await page.setViewportSize({ width: 1280, height: 844 })
    await expect(menu).not.toHaveAttribute('open')
    await page.setViewportSize({ width: 390, height: 844 })
    await expect(menu.locator('summary')).toBeVisible()
    await expect(menu).not.toHaveAttribute('open')
  })

  test('has the parts in the header, and "On this page" directly under it, wherever the page is scrolled to', async ({ page }) => {
    await page.goto('/docs/usage/restapi')
    const header = page.locator('header.app-header')
    await expect(header.getByRole('link', { name: 'API reference', exact: true })).toBeVisible()
    const gap = () => page.evaluate(() => Math.abs(document.querySelector('.docs-toc')!.getBoundingClientRect().top - Math.max(0, document.querySelector('header.app-header')!.getBoundingClientRect().bottom)))
    await expect.poll(gap).toBeLessThanOrEqual(1)
    // down, where the bars slide away, and up again, where they come back
    for (const by of [1500, -300]) {
      await page.mouse.wheel(0, by)
      await expect.poll(gap).toBeLessThanOrEqual(1)
    }
    const ground = await page.locator('.docs-toc').evaluate(element => getComputedStyle(element).backgroundColor)
    expect(ground).toBe(await page.evaluate(() => getComputedStyle(document.body).backgroundColor))
  })
})

test('leads back to the app with the focus on its page, not on nothing', async ({ page }) => {
  await page.goto('/docs/usage/quickstart')
  await page.locator('header').getByRole('link', { name: 'Open the app' }).focus()
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/$/)
  await expect(page.locator('#content')).toBeFocused()
})

// the header's search and settings go with the header of the documentation, and so would the focus they give back
for (const [name, leave] of [
  ['the search', async (page: Page) => {
    await page.locator('header').getByRole('button', { name: 'Search', exact: true }).focus()
    await page.keyboard.press('Enter')
    await page.getByRole('combobox').fill('Explorer')
    await expect(page.getByRole('option', { name: /^Explorer/ }).first()).toBeVisible()
    await page.keyboard.press('Enter')
  }],
  ['the settings', async (page: Page) => {
    await page.locator('header').getByRole('button', { name: 'Settings', exact: true }).focus()
    await page.keyboard.press('Enter')
    await page.getByRole('link', { name: 'Settings', exact: true }).focus()
    await page.keyboard.press('Enter')
  }],
] as const) {
  test(`leaves the focus on the page of the app, not on nothing, after leaving by ${name}`, async ({ page }) => {
    await page.goto('/docs/usage/quickstart')
    await leave(page)
    await expect(page).not.toHaveURL(/\/docs\//)
    await expect.poll(() => page.evaluate(() => Boolean(document.activeElement?.closest('#content, header')))).toBe(true)
  })
}

test('the menu of the documentation opens on a phone without scripts', async ({ browser, baseURL }) => {
  // a context of its own, whose pages wait for no hydration
  const context = await browser.newContext({ baseURL, viewport: { width: 390, height: 844 }, javaScriptEnabled: false })
  const page = await context.newPage()
  await page.goto('/docs/usage/quickstart')
  const menu = page.getByTestId('docs-header-menu')
  await menu.locator('summary').click()
  await expect(menu.getByRole('link', { name: 'Concepts', exact: true })).toBeVisible()
  await context.close()
})
