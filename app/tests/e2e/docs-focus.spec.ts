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

    // the group is opened by Enter on its button, the page chosen by Enter on its link: nothing is clicked
    await nav.getByRole('button', { name: 'Get started', exact: true }).focus()
    await page.keyboard.press('Enter')
    await expect(nav.getByRole('button', { name: 'Get started', exact: true })).toHaveAttribute('aria-expanded', 'true')
    await nav.getByRole('link', { name: 'Quickstart', exact: true }).focus()
    await page.keyboard.press('Enter')

    await expect(page).toHaveURL(/\/docs\/usage\/quickstart$/)
    await expect(heading(page)).toHaveText('Quickstart')
    await expect(heading(page)).toBeFocused()
    expect(await sidebarIsMarked(page)).toBe(true)
    await expect(nav.getByRole('link', { name: 'Quickstart', exact: true })).toHaveAttribute('aria-current', 'page')
    await expect(nav.getByRole('button', { name: 'Get started', exact: true })).toHaveAttribute('aria-expanded', 'true')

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
    await expect(nav.getByRole('button', { name: 'Get started', exact: true })).toHaveAttribute('aria-expanded', 'false')

    // the quickstart is in a group that is closed, so there is no link in the sidebar to it: the sidebar is made anew, with that group open
    await page.getByRole('main').getByRole('link', { name: 'Library & API', exact: true }).click()
    await expect(page).toHaveURL(/\/docs\/usage\/quickstart$/)
    await expect(heading(page)).toHaveText('Quickstart')
    await expect(heading(page)).toBeFocused()
    await expect(nav.getByRole('button', { name: 'Get started', exact: true })).toHaveAttribute('aria-expanded', 'true')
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
  test('keeps the groups the reader opened and the place it was scrolled to', async ({ page }) => {
    await page.goto('/docs')
    const nav = page.locator(SIDEBAR)
    await markSidebar(page)
    for (const group of ['Get started', 'Guides', 'Reference'])
      await nav.getByRole('button', { name: group, exact: true }).click()
    const aside = page.locator('aside').first()
    // the sidebar is longer than the window now, and the reader scrolls it
    await expect.poll(() => aside.evaluate(element => element.scrollHeight - element.clientHeight)).toBeGreaterThan(100)
    await aside.evaluate((element) => {
      element.scrollTop = 120
    })
    const before = await aside.evaluate(element => element.scrollTop)
    expect(before).toBeGreaterThan(50)

    // a link that is in view in it, by keyboard
    const href = await aside.evaluate((element) => {
      const box = element.getBoundingClientRect()
      const link = [...element.querySelectorAll<HTMLAnchorElement>('a[href^="/docs/"]')]
        .find(candidate => candidate.getBoundingClientRect().top > Math.max(box.top, 0) + 40 && candidate.getBoundingClientRect().bottom < Math.min(box.bottom, window.innerHeight) - 40)
      return link?.getAttribute('href') ?? null
    })
    expect(href).not.toBeNull()
    await aside.locator(`a[href="${href}"]`).focus()
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(new RegExp(`${href}$`))
    await expect(heading(page)).toBeFocused()

    expect(await sidebarIsMarked(page)).toBe(true)
    for (const group of ['Get started', 'Guides', 'Reference'])
      await expect(nav.getByRole('button', { name: group, exact: true })).toHaveAttribute('aria-expanded', 'true')
    // wait out what the sidebar does to put the current link in view (it moves the sidebar only where the link is not seen)
    await page.waitForTimeout(600)
    expect(await aside.evaluate(element => element.scrollTop)).toBe(before)
  })
})
