import type { Page } from '@playwright/test'
import { expect, test } from '@playwright/test'
import { gotoWaitsForHydration } from './hydration'

// The documentation in the app (GH-3419): `/docs` is its home, Swagger UI is at `/docs/rest-api/reference`, the app's links lead into
// the documentation, and the page of a network has a button to the explorer. The providers are the backend's, as they are for the explorer.

// the server's page is on the screen before the script has taken it over (GH-4668): `goto` returns when it has
gotoWaitsForHydration(test)

test.use({ viewport: { width: 1280, height: 900 } })

test.describe('the home of the documentation', () => {
  test('is /docs, a page of the app and not Swagger UI, and is the first entry of the navigation', async ({ page }) => {
    await page.goto('/docs')

    await expect(page.getByRole('heading', { level: 1, name: 'Wetterdienst' })).toBeVisible()
    await expect(page.locator('.swagger-ui')).toHaveCount(0)
    const first = page.locator('aside nav a').first()
    await expect(first).toHaveText('Wetterdienst')
    await expect(first).toHaveAttribute('href', '/docs')
    // and its own page as Markdown
    expect((await page.request.get('/docs.md')).status()).toBe(200)
  })

  test('shows the live climate stripes from the origin it is on, while the Markdown keeps the hosted address (GH-4586)', async ({ page, baseURL }) => {
    const asked = page.waitForRequest(request => request.url().includes('/stripes.svg?station=02290&start_year=1781'))
    await page.goto('/docs')

    const picture = page.getByRole('img', { name: /^Warming stripes for Hohenpeißenberg/ })
    await expect(picture).toHaveAttribute('src', '/stripes.svg?station=02290&start_year=1781')
    expect(new URL((await asked).url()).origin).toBe(new URL(baseURL!).origin)
    // `/docs.md` is what "Copy page" and llms.txt hand out: the address is the hosted instance's, for a reader of a file elsewhere
    const markdown = await (await page.request.get('/docs.md')).text()
    expect(markdown).toContain('](https://wetterdienst.eobs.org/stripes.svg?station=02290&start_year=1781)')
    expect(markdown).not.toContain('](/stripes.svg')
  })

  test('links to the REST API reference, which stays a page of the server', async ({ page }) => {
    await page.goto('/docs')
    await page.getByTestId('docs-rest-reference').click()

    await expect(page).toHaveURL(/\/docs\/rest-api\/reference$/)
    await expect(page.locator('.swagger-ui .opblock').first()).toBeVisible()
  })

  test('sends an old deep link to an operation of Swagger UI at /docs to the reference, with its hash', async ({ page }) => {
    await page.goto('/docs#/default/values_api_values_get')

    await expect(page).toHaveURL(/\/docs\/rest-api\/reference#\/default\/values_api_values_get$/)
    await expect(page.locator('.swagger-ui .opblock').first()).toBeVisible()
  })

  test('is not offered with the reference link on the other pages', async ({ page }) => {
    await page.goto('/docs/usage/restapi')

    await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible()
    await expect(page.getByTestId('docs-rest-reference')).toHaveCount(0)
  })

  test('is what the footer\'s Documentation link opens', async ({ page }) => {
    await page.goto('/about')
    await page.locator('footer').getByRole('link', { name: 'Documentation', exact: true }).click()

    await expect(page).toHaveURL(/\/docs$/)
    await expect(page.getByRole('heading', { level: 1, name: 'Wetterdienst' })).toBeVisible()
  })

  test('is the page of the MCP link of the API page, at a heading that is there', async ({ page }) => {
    await page.goto('/docs/usage/restapi#mcp-endpoint')

    await expect(page.locator('#mcp-endpoint')).toBeVisible()
  })
})

// The sidebar follows the toctrees of `docs/` (GH-3419, GH-4672): the home, then the groups under the headings of their sections (Web app, Library & API,
// Data), each group a button that opens and closes it, and only the group of the page, with the pages on the way to it, is open
test.describe('the sidebar of the documentation', () => {
  const GROUPS = ['Tools', 'Using the app', 'Get started', 'Guides', 'Reference', 'Run and fix', 'Project', 'Data']
  const SIDEBAR = 'aside [data-testid="docs-sidebar"]'
  /** The buttons that are the groups of the first level: the items with items below them of Nuxt UI's navigation, at the top of each block */
  const groupButtons = (page: Page) => page.locator(`${SIDEBAR} nav > ul > li[data-slot="itemWithChildren"] > button`)

  test('has the home, the groups in order under the headings of the Web app and the Library & API, and nothing open on the home', async ({ page }) => {
    await page.goto('/docs')
    const nav = page.locator(SIDEBAR)

    await expect(groupButtons(page)).toHaveText(GROUPS)
    await expect(nav.getByRole('heading', { level: 2 })).toHaveText(['Web app', 'Library & API'])
    // the overview and Run your own are links of the Web app, first and last, and no group
    await expect(nav.getByRole('link', { name: 'Overview of the web app', exact: true })).toHaveAttribute('href', '/docs/web-app')
    await expect(nav.getByRole('link', { name: 'Run your own', exact: true })).toHaveAttribute('href', '/docs/web-app/run-your-own')
    await expect(nav.getByRole('button', { name: 'Run your own', exact: true })).toHaveCount(0)
    for (const group of GROUPS)
      await expect(nav.getByRole('button', { name: group, exact: true })).toHaveAttribute('aria-expanded', 'false')
    await expect(nav.getByRole('link', { name: 'Wetterdienst', exact: true })).toHaveAttribute('aria-current', 'page')
    // the pages of the groups are not in the page until their group is opened
    await expect(nav.getByRole('link', { name: 'REST API', exact: true })).toHaveCount(0)
    await expect(nav.getByRole('link', { name: 'Forecast', exact: true })).toHaveCount(0)
    await nav.getByRole('button', { name: 'Tools', exact: true }).click()
    await expect(nav.getByRole('link', { name: 'Forecast', exact: true })).toHaveAttribute('href', '/docs/web-app/forecast')
    await nav.getByRole('button', { name: 'Get started', exact: true }).click()
    await expect(nav.getByRole('link', { name: 'Choose your surface', exact: true })).toHaveAttribute('href', '/docs/usage')
  })

  test('opens the group of a page of the Web app, and none of the Library & API', async ({ page }) => {
    await page.goto('/docs/web-app/map')
    const nav = page.locator(SIDEBAR)

    for (const group of GROUPS)
      await expect(nav.getByRole('button', { name: group, exact: true })).toHaveAttribute('aria-expanded', group === 'Tools' ? 'true' : 'false')
    await expect(nav.getByRole('link', { name: 'Map', exact: true })).toHaveAttribute('aria-current', 'page')
    // an old address of the web app's one page leads to the page that has the heading
    await page.goto('/docs/usage/app#rate-limit')
    await expect(page).toHaveURL(/\/docs\/web-app\/run-your-own#rate-limit$/)
    await expect(nav.getByRole('link', { name: 'Run your own', exact: true })).toHaveAttribute('aria-current', 'page')
  })

  test('names a navigation for each part of the sidebar, and the table of contents, which are navigations of the page', async ({ page }) => {
    await page.goto('/docs/usage/restapi')

    for (const name of ['Wetterdienst', 'Web app', 'Library & API', 'Data'])
      await expect(page.getByRole('navigation', { name, exact: true }), name).toHaveCount(1)
    await expect(page.getByRole('navigation', { name: 'On this page', exact: true })).toHaveCount(1)
  })

  test('opens the group of a page of usage and no other, and marks the page', async ({ page }) => {
    await page.goto('/docs/usage/restapi')
    const nav = page.locator(SIDEBAR)

    for (const group of GROUPS)
      await expect(nav.getByRole('button', { name: group, exact: true })).toHaveAttribute('aria-expanded', group === 'Reference' ? 'true' : 'false')
    // the REST API has pages of its own below it (GH-5030), so it is a group, and its own page the group's "Overview"
    await expect(nav.getByRole('button', { name: 'REST API', exact: true })).toHaveAttribute('aria-expanded', 'true')
    await expect(nav.getByRole('link', { name: 'Overview of REST API', exact: true })).toHaveAttribute('aria-current', 'page')
    await expect(nav.getByRole('link', { name: 'Get values', exact: true })).toHaveAttribute('href', '/docs/usage/restapi/values')
    await expect(nav.getByRole('link', { name: 'Quickstart', exact: true })).toHaveCount(0)
  })

  test('opens the chain down to a resolution, and only that: Data, Providers, DWD, Observation, and has the current page in view', async ({ page }) => {
    await page.goto('/docs/data/provider/dwd/observation/daily')
    const nav = page.locator(SIDEBAR)

    for (const group of GROUPS)
      await expect(nav.getByRole('button', { name: group, exact: true })).toHaveAttribute('aria-expanded', group === 'Data' ? 'true' : 'false')
    for (const name of ['Providers', 'DWD', 'Observation'])
      await expect(nav.getByRole('button', { name, exact: true })).toHaveAttribute('aria-expanded', 'true')
    // the other providers are closed: a page of theirs is not there, and the network's own pages are
    await expect(nav.getByRole('button', { name: 'AEMET', exact: true })).toHaveAttribute('aria-expanded', 'false')
    const current = nav.getByRole('link', { name: 'daily', exact: true })
    await expect(current).toHaveAttribute('aria-current', 'page')
    await expect(nav.getByRole('link', { name: 'hourly', exact: true })).toHaveCount(1)
    await expect(nav.getByRole('link', { name: 'REST API', exact: true })).toHaveCount(0)
    // the sidebar is longer than the window on a page this deep, and the current page is in it (and the page itself is not scrolled)
    await expect(current).toBeInViewport()
    expect(await page.evaluate(() => window.scrollY)).toBe(0)
  })

  test('names the own page of a group "Overview" and says of what, for the one who does not see the button above it', async ({ page }) => {
    await page.goto('/docs/data/provider/dwd/observation')
    const nav = page.locator(SIDEBAR)

    await expect(nav.getByRole('button', { name: 'Observation', exact: true })).toHaveAttribute('aria-expanded', 'true')
    const own = nav.getByRole('link', { name: 'Overview of Observation', exact: true })
    await expect(own).toHaveText('Overview')
    await expect(own).toHaveAttribute('aria-current', 'page')
    // the own page of Providers and of Data, and the overview of the providers under its own title
    await expect(nav.getByRole('link', { name: 'Overview of Providers', exact: true })).toHaveAttribute('href', '/docs/data/provider')
    await expect(nav.getByRole('link', { name: 'Overview of Data', exact: true })).toHaveAttribute('href', '/docs/data')
    await expect(nav.getByRole('link', { name: 'Providers at a glance', exact: true })).toHaveAttribute('href', '/docs/data/overview')
  })

  test('opens a group the reader asks for, and keeps it open (the sidebar is kept from page to page, GH-4653)', async ({ page }) => {
    await page.goto('/docs')
    const nav = page.locator(SIDEBAR)

    await nav.getByRole('button', { name: 'Get started', exact: true }).click()
    await nav.getByRole('button', { name: 'Reference', exact: true }).click()
    await expect(nav.getByRole('button', { name: 'Reference', exact: true })).toHaveAttribute('aria-expanded', 'true')
    await expect(nav.getByRole('button', { name: 'Get started', exact: true })).toHaveAttribute('aria-expanded', 'true')
    await nav.getByRole('button', { name: 'REST API', exact: true }).click()
    await nav.getByRole('link', { name: 'Overview of REST API', exact: true }).click()

    await expect(page).toHaveURL(/\/docs\/usage\/restapi$/)
    await expect(nav.getByRole('link', { name: 'Overview of REST API', exact: true })).toHaveAttribute('aria-current', 'page')
    await expect(nav.getByRole('button', { name: 'Reference', exact: true })).toHaveAttribute('aria-expanded', 'true')
    await expect(nav.getByRole('button', { name: 'Get started', exact: true })).toHaveAttribute('aria-expanded', 'true')
    // a page of another group, by a link of the sidebar: its group is opened by the reader, and the others stay as they were
    await nav.getByRole('button', { name: 'Run and fix', exact: true }).click()
    await nav.getByRole('link', { name: 'Docker', exact: true }).click()
    await expect(page).toHaveURL(/\/docs\/usage\/docker$/)
    await expect(nav.getByRole('link', { name: 'Docker', exact: true })).toHaveAttribute('aria-current', 'page')
    await expect(nav.getByRole('button', { name: 'Run and fix', exact: true })).toHaveAttribute('aria-expanded', 'true')
    await expect(nav.getByRole('button', { name: 'Reference', exact: true })).toHaveAttribute('aria-expanded', 'true')
  })

  test('opens the group of a page reached by a link of another page, which the sidebar did not show', async ({ page }) => {
    await page.goto('/docs')
    const nav = page.locator(SIDEBAR)
    await expect(nav.getByRole('button', { name: 'Reference', exact: true })).toHaveAttribute('aria-expanded', 'false')

    await page.getByRole('main').getByRole('link', { name: 'REST API', exact: true }).first().click()

    await expect(page).toHaveURL(/\/docs\/usage\/restapi$/)
    await expect(nav.getByRole('button', { name: 'Reference', exact: true })).toHaveAttribute('aria-expanded', 'true')
    await expect(nav.getByRole('link', { name: 'Overview of REST API', exact: true })).toHaveAttribute('aria-current', 'page')
  })

  test('has previous and next links that follow the walk of the toctrees, page after page, by the links', async ({ page }) => {
    await page.goto('/docs/usage/quickstart')
    await expect(page.getByRole('heading', { level: 1, name: 'Quickstart' })).toBeVisible()

    // after the home and the quickstart come the concepts, then the page that says where to go, then the first guide: each page has its own
    // neighbours, so that the second "Next" is not the first again (a page is a new instance with every address)
    await page.getByRole('link', { name: /^Concepts/ }).last().click()
    await expect(page).toHaveURL(/\/docs\/usage\/concepts$/)
    await expect(page.getByRole('heading', { level: 1, name: 'Concepts' })).toBeVisible()
    await expect(page.getByRole('link', { name: /^Quickstart/ }).last()).toHaveAttribute('href', '/docs/usage/quickstart')
    await expect(page.getByRole('link', { name: /^Choose your surface/ }).last()).toHaveAttribute('href', '/docs/usage')

    await page.getByRole('link', { name: /^Choose your surface/ }).last().click()
    await expect(page).toHaveURL(/\/docs\/usage$/)
    await expect(page.getByRole('heading', { level: 1, name: 'Usage' })).toBeVisible()
    await expect(page.getByRole('link', { name: /^Concepts/ }).last()).toHaveAttribute('href', '/docs/usage/concepts')
    await expect(page.getByRole('link', { name: /^Python Examples/ }).last()).toHaveAttribute('href', '/docs/usage/python-examples')
  })

  // the file is a file of the server, and the app answers an address it has no file for with its own page and a 200
  for (const [name, answer] of [
    ['missing (404)', { status: 404, contentType: 'text/plain', body: 'not found' }],
    ['the shell of the app (200, HTML)', { status: 200, contentType: 'text/html', body: '<!DOCTYPE html><html><head></head><body></body></html>' }],
  ] as const) {
    test(`reads the page with no sidebar where the navigation file is ${name}`, async ({ page }) => {
      await page.route('**/docs-navigation.json*', route => route.fulfill(answer))
      // the server draws a page of the documentation with its sidebar and the browser takes the file from the page's payload (GH-4668): the file the
      // browser asks for is the one of a page it goes to from another, so it goes there
      await page.goto('/about')
      await page.evaluate(() => (window as unknown as { useNuxtApp: () => { $router: { push: (to: string) => Promise<unknown> } } }).useNuxtApp().$router.push('/docs/usage/restapi'))

      await expect(page.getByRole('heading', { level: 1, name: 'REST API' })).toBeVisible()
      await expect(groupButtons(page)).toHaveCount(0)
      await expect(page.locator(`${SIDEBAR} a`)).toHaveCount(0)
    })
  }

  test('asks for the navigation file with the build\'s id, so that a new deploy is not served the old sidebar', async ({ page }) => {
    const asked = page.waitForRequest(request => request.url().includes('/docs-navigation.json'))
    // the server asks for it where it draws the page: the browser asks when it goes to the documentation from another page
    await page.goto('/about')
    await page.evaluate(() => (window as unknown as { useNuxtApp: () => { $router: { push: (to: string) => Promise<unknown> } } }).useNuxtApp().$router.push('/docs'))

    expect(new URL((await asked).url()).searchParams.get('v')).toBeTruthy()
  })
})

test.describe('the page of a network', () => {
  test('has a button that opens the explorer on the provider and the network', async ({ page }) => {
    await page.goto('/docs/data/provider/dwd/observation')
    const button = page.getByTestId('docs-open-explorer')

    await expect(button).toHaveText('Open in explorer', { timeout: 30_000 })
    await expect(button).toHaveAttribute('href', '/explorer?provider=dwd&network=observation')
    await button.click()
    await expect(page).toHaveURL(/\/explorer\?provider=dwd&network=observation/)
  })

  // the server asks for the providers where it draws a page of a network (GH-4668) and the browser takes them from the page's payload: it asks for none
  test('has none on the page of a network the explorer cannot read, which the providers are in the page for', async ({ page }) => {
    const asked: string[] = []
    page.on('request', request => request.url().includes('/api/providers') && asked.push(request.url()))
    for (const path of ['/docs/data/provider/dwd/radar', '/docs/data/provider/dwd/alerts']) {
      await page.goto(path)
      await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible()
      await expect(page.getByTestId('docs-open-explorer'), path).toHaveCount(0)
    }
    expect(asked).toEqual([])
  })

  test('has the button in the page the server sends for a network the explorer can read', async ({ request }) => {
    const html = await (await request.get('/docs/data/provider/dwd/observation')).text()
    expect(html).toContain('data-testid="docs-open-explorer"')
    expect(html).toContain('href="/explorer?provider=dwd&amp;network=observation"')
  })

  test('asks for the providers on no other page, which has no button and needs no backend', async ({ page }) => {
    const asked: string[] = []
    page.on('request', request => request.url().includes('/api/providers') && asked.push(request.url()))
    for (const path of ['/docs', '/docs/data/provider/dwd', '/docs/data/provider/dwd/observation/daily', '/docs/usage/restapi']) {
      await page.goto(path)
      await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible()
      await expect(page.getByTestId('docs-open-explorer'), path).toHaveCount(0)
    }
    expect(asked).toEqual([])
  })
})

test.describe('the app\'s pages link to their page of the documentation', () => {
  const cases: Array<[string, string]> = [
    ['/explorer', '/docs/web-app/explorer'],
    ['/glossary', '/docs/data/parameters'],
    ['/providers', '/docs/data/provider'],
    ['/providers/dwd', '/docs/data/provider/dwd'],
  ]
  for (const [path, target] of cases) {
    test(`${path} -> ${target}`, async ({ page }) => {
      await page.goto(path)
      const link = page.getByTestId('docs-link')

      await expect(link).toHaveAttribute('href', target)
      await link.click()
      await expect(page).toHaveURL(new RegExp(`${target}$`))
      await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible()
      // the anchor of a link is a heading that is there
      if (target.includes('#'))
        await expect(page.locator(`#${target.split('#')[1]}`)).toBeVisible()
    })
  }
})
