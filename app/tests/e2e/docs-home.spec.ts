import type { Page } from '@playwright/test'
import { expect, test } from '@playwright/test'
import { stubDocsPicture } from './docs-picture'
import { gotoWaitsForHydration } from './hydration'

// The documentation in the app (GH-3419): `/docs` is its home, Swagger UI is at `/docs/rest-api/reference`, the app's links lead into
// the documentation, and the page of a network has a button to the explorer. The providers are the backend's, as they are for the explorer.

// the server's page is on the screen before the script has taken it over (GH-4668): `goto` returns when it has
gotoWaitsForHydration(test)
test.beforeEach(({ page }) => stubDocsPicture(page))

test.use({ viewport: { width: 1280, height: 900 } })

test.describe('the home of the documentation', () => {
  test('is /docs, a page of the app and not Swagger UI, and is where the name in the header leads', async ({ page }) => {
    await page.goto('/docs')

    await expect(page.getByRole('heading', { level: 1, name: 'Wetterdienst' })).toBeVisible()
    await expect(page.locator('.swagger-ui')).toHaveCount(0)
    const name = page.locator('header').getByRole('link', { name: 'Wetterdienst Docs' })
    await expect(name).toHaveAttribute('href', '/docs')
    await expect(name).toHaveAttribute('aria-current', 'page')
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

  test('is the page of the MCP link of the API page', async ({ page }) => {
    await page.goto('/docs/usage/mcp')

    await expect(page.getByRole('main').getByRole('heading', { level: 1 })).toContainText('MCP')
  })
})

// The side menu lists the part of the documentation the page is in (GH-3419, GH-5029): Guides, Data, API reference or Web app, the four
// parts of the documentation's header; at most two levels of links, the pages below a page shown only on it or below it
test.describe('the side menu and the header of the documentation', () => {
  const SIDEBAR = 'aside [data-testid="docs-sidebar"]'
  const tabs = (page: Page) => page.locator('header').getByRole('navigation', { name: 'Documentation', exact: true })

  test('is not there on the home, whose four parts are the header\'s, none of them marked', async ({ page }) => {
    await page.goto('/docs')
    const names = ['Guides', 'Data', 'API reference', 'Web app']

    await expect(page.locator(SIDEBAR)).toHaveCount(0)
    await expect(tabs(page).getByRole('link')).toHaveText(names)
    await expect(tabs(page).locator('[aria-current]')).toHaveCount(0)
    await expect(page.getByTestId('docs-crumbs')).toHaveCount(0)
    await expect(page.locator('header').getByRole('link', { name: 'Open the app' })).toHaveAttribute('href', '/')
    // the header of the app's tools is not there
    await expect(page.locator('header').getByRole('link', { name: 'Forecast', exact: true })).toHaveCount(0)
  })

  test('lists only the guides on a guide, and marks the page and its part', async ({ page }) => {
    await page.goto('/docs/usage/concepts')
    const nav = page.locator(SIDEBAR)

    await expect(nav.getByRole('heading', { level: 2 })).toHaveText(['Get started', 'Guides', 'Run and fix', 'Project'])
    await expect(nav.getByRole('link', { name: 'Concepts', exact: true })).toHaveAttribute('aria-current', 'page')
    await expect(nav.getByRole('link', { name: 'REST API', exact: true })).toHaveCount(0)
    await expect(tabs(page).getByRole('link', { name: 'Guides', exact: true })).toHaveAttribute('aria-current', 'true')
    await expect(page.getByTestId('docs-crumbs').getByRole('link')).toHaveText(['Guides'])
  })

  test('lists only the reference on a page of the API, and only the Web app on one of the app', async ({ page }) => {
    await page.goto('/docs/usage/restapi')
    await expect(page.locator(SIDEBAR).getByRole('heading', { level: 2 })).toHaveText(['Reference'])
    await expect(tabs(page).getByRole('link', { name: 'API reference', exact: true })).toHaveAttribute('aria-current', 'true')

    await page.goto('/docs/web-app/map')
    await expect(page.locator(SIDEBAR).getByRole('heading', { level: 2 })).toHaveText(['Tools', 'Using the app'])
    await expect(page.locator(SIDEBAR).getByRole('link', { name: 'Overview of the web app', exact: true })).toHaveAttribute('href', '/docs/web-app')
    // an old address of the web app's one page leads to the page that has the heading
    await page.goto('/docs/usage/app#rate-limit')
    await expect(page).toHaveURL(/\/docs\/web-app\/run-your-own#rate-limit$/)
    await expect(page.locator(SIDEBAR).getByRole('link', { name: 'Run your own', exact: true })).toHaveAttribute('aria-current', 'page')
  })

  test('changes to the provider on its pages: its networks, the current network\'s resolutions, and the others', async ({ page }) => {
    await page.goto('/docs/data/provider/dwd/observation/daily')
    const nav = page.locator(SIDEBAR)

    await expect(nav.getByRole('heading', { level: 2 })).toHaveText(['Data', 'DWD', 'Other providers'])
    const current = nav.getByRole('link', { name: 'daily', exact: true })
    await expect(current).toHaveAttribute('aria-current', 'page')
    await expect(nav.getByRole('link', { name: 'hourly', exact: true })).toHaveCount(1)
    await expect(nav.getByRole('link', { name: 'AEMET', exact: true })).toHaveAttribute('href', '/docs/data/provider/aemet')
    await expect(nav.getByRole('link', { name: 'All providers', exact: true })).toHaveAttribute('href', '/docs/data/provider')
    await expect(current).toBeInViewport()
    expect(await page.evaluate(() => window.scrollY)).toBe(0)
    await expect(page.getByTestId('docs-crumbs').getByRole('link')).toHaveText(['Data', 'Providers', 'DWD', 'Observation'])
  })

  test('has the pages of the REST API below its link in the API reference, and only there (GH-5030)', async ({ page }) => {
    const nav = page.locator(SIDEBAR)
    await page.goto('/docs/usage/python-api')
    await expect(nav.getByRole('link', { name: 'REST API', exact: true })).toHaveAttribute('href', '/docs/usage/restapi')
    await expect(nav.getByRole('link', { name: 'Get values', exact: true })).toHaveCount(0)

    await nav.getByRole('link', { name: 'REST API', exact: true }).click()
    await expect(nav.getByRole('link', { name: 'REST API', exact: true })).toHaveAttribute('aria-current', 'page')
    await nav.getByRole('link', { name: 'Get values', exact: true }).click()
    await expect(page).toHaveURL(/\/docs\/usage\/restapi\/values$/)
    await expect(nav.getByRole('link', { name: 'Get values', exact: true })).toHaveAttribute('aria-current', 'page')
    await expect(page.getByTestId('docs-crumbs').getByRole('link')).toHaveText(['API reference', 'REST API'])
  })

  test('cuts off no link, however deep the page', async ({ page }) => {
    for (const path of ['/docs/data/provider/dwd/observation', '/docs/data/provider/dwd/observation/10_minutes']) {
      await page.goto(path)
      const cut = await page.locator(`${SIDEBAR} a`).evaluateAll((links) => {
        const aside = links[0]!.closest('aside')!.getBoundingClientRect()
        return links.filter(link => link.getBoundingClientRect().right > aside.right || link.scrollWidth > link.clientWidth).map(link => link.textContent)
      })
      expect(cut, path).toEqual([])
    }
  })

  test('has the menu, the parts and the path in the page the server sends', async ({ request }) => {
    const html = await (await request.get('/docs/data/provider/dwd/observation')).text()
    expect(html).toContain('href="/docs/data/provider/dwd/observation/daily"')
    expect(html).toContain('data-testid="docs-crumbs"')
    expect(html).toMatch(/aria-current="true"[^>]*>\s*Data\s*</)
    // and in the structured data, the same pages above this one
    expect(html).toContain('/docs/data/provider"')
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
