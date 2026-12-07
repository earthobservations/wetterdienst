import { expect, test } from '@playwright/test'

// The documentation in the app (GH-3419): `/docs` is its home, Swagger UI is at `/docs/rest-api/reference`, the app's links lead into
// the documentation, and the page of a network has a button to the explorer. The providers are the backend's, as they are for the explorer.

test.use({ viewport: { width: 1280, height: 900 } })

test.describe('the home of the documentation', () => {
  test('is /docs, a page of the app and not Swagger UI, and is the first entry of the navigation', async ({ page }) => {
    await page.goto('/docs')

    await expect(page.getByRole('heading', { level: 1, name: 'Overview' })).toBeVisible()
    await expect(page.locator('.swagger-ui')).toHaveCount(0)
    const first = page.locator('aside nav a').first()
    await expect(first).toHaveText('Overview')
    await expect(first).toHaveAttribute('href', '/docs')
    // and its own page as Markdown
    expect((await page.request.get('/docs.md')).status()).toBe(200)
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
    await expect(page.getByRole('heading', { level: 1, name: 'Overview' })).toBeVisible()
  })

  test('is the page of the MCP link of the API page, at a heading that is there', async ({ page }) => {
    await page.goto('/docs/usage/restapi#mcp-endpoint')

    await expect(page.locator('#mcp-endpoint')).toBeVisible()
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

  test('has none on the page of a network the explorer cannot read, once the providers are in', async ({ page }) => {
    for (const path of ['/docs/data/provider/dwd/radar', '/docs/data/provider/dwd/alerts']) {
      const providers = page.waitForResponse(response => response.url().includes('/api/providers'))
      await page.goto(path)
      await providers
      await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible()
      await expect(page.getByTestId('docs-open-explorer'), path).toHaveCount(0)
    }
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
    ['/explorer', '/docs/usage/app#what-is-in-it'],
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
