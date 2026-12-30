import type { Locator, Page } from '@playwright/test'
import { expect, test } from '@playwright/test'
import { stubDocsPicture } from './docs-picture'
import { gotoWaitsForHydration } from './hydration'

// The documentation in the search of the header (GH-3419): a group "Documentation" of the pages and sections of `/docs`, found by their headings and opened
// at them. Its index is a file of the app (`/docs-search.json`), loaded when the search first opens; the other groups are asked of the backend as ever.

// the server's page is on the screen before the script has taken it over (GH-4668): `goto` returns when it has
gotoWaitsForHydration(test)
test.beforeEach(({ page }) => stubDocsPicture(page))

const group = (page: Page): Locator => page.getByRole('group', { name: 'Documentation', exact: true })

async function openSearch(page: Page, path = '/about') {
  await page.goto(path)
  const field = page.getByRole('combobox', { name: 'Search' })
  // the shortcut is listened for once the page has hydrated: a press before is lost, so it is made again until the dialog is there (and never while it is)
  await expect(async () => {
    if (!(await field.isVisible()))
      await page.keyboard.press('Control+K')
    await expect(field).toBeVisible({ timeout: 1000 })
  }).toPass()
  await expect(field).toBeFocused()
  return field
}

test.describe('the search of the documentation', () => {
  test.use({ viewport: { width: 1280, height: 900 } })

  test('loads the index when the search first opens, not with the page', async ({ page }) => {
    const asked: string[] = []
    const refused: string[] = []
    page.on('request', (request) => {
      if (request.url().includes('/docs-search.json'))
        asked.push(request.url())
    })
    // the policy (`connect-src 'self'`) lets the app's own file through: nothing is reported as blocked
    page.on('console', (message) => {
      if (/content security policy/i.test(message.text()))
        refused.push(message.text())
    })
    await page.goto('/about')
    await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible()
    expect(asked).toEqual([])
    const answered = page.waitForResponse(answer => answer.url().includes('/docs-search.json'))
    await expect(async () => {
      await page.keyboard.press('Control+K')
      await expect.poll(() => asked.length, { timeout: 1500 }).toBe(1)
    }).toPass()
    const response = await answered
    expect(response.status()).toBe(200)
    expect(response.headers()['content-type']).toMatch(/json/)
    expect(refused).toEqual([])
  })

  test('finds the page for a word and its other forms first, with the sections below it, and opens it', async ({ page }) => {
    const field = await openSearch(page)
    await field.fill('interpolate')
    const options = group(page).getByRole('option')
    await expect(options.first()).toContainText('Interpolate to a point')
    await expect(group(page).locator('[lang="en"]').first()).toBeVisible()
    await options.first().click()

    await expect(page).toHaveURL(/\/docs\/usage\/restapi\/interpolate$/)
    await expect(page.getByRole('heading', { level: 1, name: 'Interpolate to a point' })).toBeVisible()
  })

  test('opens a section at its heading', async ({ page }) => {
    const field = await openSearch(page, '/docs')
    await field.fill('rate limit')
    const option = group(page).getByRole('option').first()
    await expect(option).toContainText('Rate limit')
    await option.click()

    await expect(page).toHaveURL(/\/docs\/web-app\/run-your-own#rate-limit$/)
    await expect(page.locator('#rate-limit')).toBeInViewport()
  })

  test('is reached by the keyboard as the other groups are, and said in the live region', async ({ page }) => {
    const field = await openSearch(page)
    await field.fill('docker')
    const first = group(page).getByRole('option').first()
    await expect(first).toContainText('Docker')
    // the live region says how many results there are, then how many in each group
    await expect(page.locator('p[role="status"]')).toContainText(/Documentation: \d+/)
    // the arrow keys walk the one list (the other groups' results come first), and Enter opens the option that is active. A press down and up first makes the
    // mark the reader's own: without one it goes to a station that arrives right after, and above, where this option was the first and no press followed (GH-5306)
    await field.press('ArrowDown')
    await field.press('ArrowUp')
    for (let step = 0; step < 40 && (await first.getAttribute('aria-selected')) !== 'true'; step++)
      await field.press('ArrowDown')
    await expect(first).toHaveAttribute('aria-selected', 'true')
    await expect(field).toHaveAttribute('aria-activedescendant', (await first.getAttribute('id'))!)
    await field.press('Enter')
    await expect(page).toHaveURL(/\/docs\/usage\/docker$/)
  })

  test('puts the action the text names above the documentation, and Enter runs it', async ({ page }) => {
    const field = await openSearch(page)
    await field.fill('dark')
    await expect(group(page).getByRole('option').first()).toBeVisible()
    // the groups are by the best match: the theme's own group, with "Dark" the active option, comes before the sections that say the word
    await expect(page.getByRole('option').first()).toHaveText('Dark')
    await expect(page.getByRole('option').first()).toHaveAttribute('aria-selected', 'true')
    await field.press('Enter')
    await expect(page.locator('html')).toHaveClass(/dark/)
    await expect(page).toHaveURL(/\/about$/)
  })

  test('puts the group with the best match first, the page of the documentation that is meant for `interpolate`', async ({ page }) => {
    const field = await openSearch(page)
    await field.fill('interpolate')
    await expect(group(page).getByRole('option').first()).toBeVisible()
    await expect(page.getByRole('option').first()).toContainText('Interpolate to a point')
  })

  // Photon answers almost any word with something (`tests/e2e/mock-photon.mjs` has the shapes of the live answers): a district called Docker, a county McPherson,
  // and for the others a street, an office, a shop, which the app's server leaves out. A place is ranked as the rest are, so it is not above the documentation for that
  test('has the places that Photon answers to a word of the documentation after the page, or leave the documentation first where none is left', async ({ page }) => {
    const field = await openSearch(page)
    const headings = () => page.locator('[role="group"] > [role="presentation"]').allInnerTexts()
    for (const [query, first] of [['interpolate', 'Interpolate to a point'], ['statistics', 'Get statistics'], ['compact', 'Compact format'], ['mcp', 'MCP server'], ['station ids', 'Find a station by WMO, WIGOS or ICAO id']] as const) {
      await field.fill(query)
      await expect(group(page).getByRole('option').first()).toContainText(first)
      // the live answer is waited for: the places group is there or not by now
      await page.waitForTimeout(1500)
      expect((await headings())[0], query).toBe('DOCUMENTATION')
      await expect(page.getByRole('option').first()).toContainText(first)
    }
    // a district named as the text is as good a match as the page that is, and a tie is the order of the groups: the place first
    await field.fill('docker')
    await expect(page.getByRole('group', { name: 'Places', exact: true })).toBeVisible()
    expect((await headings()).slice(0, 2)).toEqual(['PLACES', 'DOCUMENTATION'])
    // and a city named as the text is above everything but what is named exactly
    await field.fill('hamburg')
    // (the places of the text before are shown until the new ones are there)
    await expect(page.getByRole('group', { name: 'Places', exact: true }).getByRole('option').first()).toContainText('Hamburg')
    expect((await headings())[0]).toBe('PLACES')
    await expect(page.getByRole('option').first()).toContainText('Hamburg')
  })

  test('answers the queries of the documentation with the page that is meant', async ({ page }) => {
    const field = await openSearch(page)
    for (const [query, first] of [['compact', 'Compact format'], ['station ids', 'Find a station by WMO, WIGOS or ICAO id'], ['mcp', 'MCP server'], ['statistics', 'Get statistics']] as const) {
      await field.fill(query)
      await expect(group(page).getByRole('option').first()).toContainText(first)
    }
  })
})

test.describe('the search of the documentation on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 } })

  test('is a group of the bar that the search opens as, and opens a page', async ({ page }) => {
    await page.goto('/about')
    await page.getByRole('button', { name: 'Search' }).first().click()
    const field = page.getByRole('combobox', { name: 'Search' })
    // (a word whose first result is a page of `docs/` itself: the entries of the parameters are written by the generator, which a build of the app may not have run)
    await field.fill('station ids')
    await expect(group(page)).toBeVisible()
    await expect(group(page).getByRole('option').first()).toContainText('Find a station by WMO, WIGOS or ICAO id')
    await group(page).getByRole('option').first().click()
    await expect(page).toHaveURL(/\/docs\/usage\/station_ids$/)
  })
})
