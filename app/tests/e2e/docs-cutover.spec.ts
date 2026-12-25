import { expect, test } from '@playwright/test'
import { gotoWaitsForHydration } from './hydration'

// What the documentation needs to stand alone (GH-3419), through the running app: the addresses it had at Read the Docs, and `llms.txt` with
// the pages it lists. The search is `search-docs.spec.ts`.

// the server's page is on the screen before the script has taken it over (GH-4668): `goto` returns when it has
gotoWaitsForHydration(test)

test.use({ viewport: { width: 1280, height: 900 } })

// the instance's address in the files: the setting's default, which the suite does not change
const SITE = 'https://wetterdienst.eobs.org'

test.describe('the old addresses of the documentation', () => {
  test('answer a 301 to the page, which the browser opens at the heading of the fragment it was asked for', async ({ page, request }) => {
    // the server's answer: a permanent redirect with no fragment, which it never sees
    const answer = await request.get('/docs/usage/restapi.html', { maxRedirects: 0 })
    expect(answer.status()).toBe(301)
    expect(answer.headers().location).toBe('/docs/usage/restapi')
    expect((await request.get('/docs/usage/index.html', { maxRedirects: 0 })).headers().location).toBe('/docs/usage')
    // the pages Sphinx had and the app has no counterpart of lead to the home of the documentation
    for (const path of ['/docs/genindex.html', '/docs/search.html', '/docs/py-modindex.html', '/docs/_sources/usage/restapi.md', '/docs/apidocs/index.html', '/docs/_static/basic.css']) {
      const other = await request.get(path, { maxRedirects: 0 })
      expect([path, other.status(), other.headers().location]).toEqual([path, 301, '/docs'])
    }

    // the browser: the fragment of the old address is the fragment of the page it ends at (a `Location` with none inherits it), and the page shows that heading
    await page.goto('/docs/usage/restapi.html#mcp-endpoint')
    await expect(page).toHaveURL(/\/docs\/usage\/restapi#mcp-endpoint$/)
    await expect(page.locator('#mcp-endpoint')).toBeVisible()
    await expect(page.locator('#mcp-endpoint')).toBeInViewport()
    // and an id that only Sphinx gave the heading is followed to the heading by the page
    await page.goto('/docs/usage/migrating.html#migrating-from-0-139-0')
    await expect(page).toHaveURL(/\/docs\/usage\/migrating#migrating-from-0-139-0$/)
    await expect(page.locator('#migrating-from-01390')).toBeInViewport()
  })

  test('open the fold of the old REST sections for the address of one of them, from a load and from a link of the page', async ({ page }) => {
    const fold = page.locator('details', { has: page.locator('#providers') })
    // the sections are folded away: none is seen, and "On this page" names none
    await page.goto('/docs/usage/restapi')
    await expect(page.locator('#providers')).toBeHidden()
    await expect(page.locator('.docs-toc a[href$="#providers"]')).toHaveCount(0)
    await expect(page.locator('.docs-toc a[href$="#endpoints"]').first()).toBeAttached()

    await page.goto('/docs/usage/restapi#providers')
    await expect(fold).toHaveAttribute('open', '')
    await expect(page.locator('#providers')).toBeInViewport()

    // the same within the app, which scrolls there itself and no browser opens anything
    await page.goto('/docs/usage/restapi')
    await page.evaluate(() => (window as unknown as { useNuxtApp: () => { $router: { push: (to: string) => Promise<unknown> } } }).useNuxtApp().$router.push('/docs/usage/restapi#coverage'))
    await expect(page.locator('#coverage')).toBeInViewport()
  })

  test('lead the page that was divided, usage/app, and each anchor it had, to the page that has the heading now (GH-4672)', async ({ page, request }) => {
    // the server sends the page, `.html` or not, to the overview of the Web app
    for (const path of ['/docs/usage/app', '/docs/usage/app.html']) {
      const answer = await request.get(path, { maxRedirects: 0 })
      expect([path, answer.status(), answer.headers().location]).toEqual([path, 301, '/docs/web-app'])
    }
    // the fragment never reaches it: the browser keeps it, and the page leads it on to the page with the heading
    await page.goto('/docs/usage/app.html#rate-limit')
    await expect(page).toHaveURL(/\/docs\/web-app\/run-your-own#rate-limit$/)
    await expect(page.locator('#rate-limit')).toBeInViewport()
    await page.goto('/docs/usage/app#weather-warnings')
    await expect(page).toHaveURL(/\/docs\/web-app\/map#weather-warnings$/)
    await expect(page.locator('#weather-warnings')).toBeInViewport()
    // an anchor the overview has stays on it, and the address alone is the overview
    await page.goto('/docs/usage/app.html#what-is-in-it')
    await expect(page).toHaveURL(/\/docs\/web-app\/?#what-is-in-it$/)
    await expect(page.locator('#what-is-in-it')).toBeInViewport()
  })
})

test.describe('llms.txt and llms-full.txt', () => {
  test('are served as text, with the address of this instance, every page in the first and the first in the second', async ({ request }) => {
    const index = await request.get('/llms.txt')
    expect(index.status()).toBe(200)
    expect(index.headers()['content-type']).toMatch(/^text\/plain/)
    const text = await index.text()
    expect(text).toMatch(/^# Wetterdienst\n\n> /)
    expect(text).not.toMatch(/readthedocs/i)
    expect(text).not.toContain('llms-site.invalid')
    // the addresses are the instance's (`NUXT_PUBLIC_SITE_URL`, the hosted one's by default), and the path of each is a page of the documentation that the server answers as Markdown
    const urls = [...text.split('\n## Source')[0]!.matchAll(/^- \[[^\]]+\]\((https?:\/\/[^)]+)\)/gm)].map(match => match[1]!)
    expect(urls.length).toBeGreaterThanOrEqual(198)
    expect(urls.every(url => url.startsWith(`${SITE}/docs`) && url.endsWith('.md'))).toBe(true)
    for (let at = 0; at < urls.length; at += 20) {
      const answers = await Promise.all(urls.slice(at, at + 20).map(url => request.get(new URL(url).pathname)))
      for (const [offset, answer] of answers.entries()) {
        expect([urls[at + offset], answer.status()]).toEqual([urls[at + offset], 200])
        expect(answer.headers()['content-type']).toMatch(/^text\/markdown/)
      }
    }

    const full = await request.get('/llms-full.txt')
    expect(full.status()).toBe(200)
    expect(full.headers()['content-type']).toMatch(/^text\/plain/)
    const body = await full.text()
    expect(body.length).toBeGreaterThan(1_000_000)
    expect(body.startsWith(`<!-- ${SITE}/docs.md -->`)).toBe(true)
    expect(body).not.toContain('llms-site.invalid')
  })
})
