import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'
import { LANGUAGE_COOKIE } from '../../shared/utils/locales'
import { mockBackend } from './accessibility/mock-backend'
import { gotoWaitsForHydration } from './hydration'

// The language of the documentation and of the page around it (GH-4709, GH-4716). The documentation (`/docs/**`) is English and has one URL, and the page around it
// (header, footer) follows the language the reader picked, so `<html lang>` is the pick's and the parts that are English say so (`lang="en"`, WCAG 3.1.2): the page
// with its text and its table of contents, and the sidebar. A 404 of the documentation (`/docs/typo`) is the error page of the app, whose text is the page's own
// language (its catalogue), and follows the pick as any page of the documentation does: it has no English part, so none says so.

gotoWaitsForHydration(test)

const messages = (code: string) => JSON.parse(readFileSync(fileURLToPath(new URL(`../../i18n/locales/${code}.json`, import.meta.url)), 'utf-8'))

test.describe('a page of the documentation', () => {
  test('is sent with the page, its table of contents and the sidebar in English', async ({ request }) => {
    // the server reads neither the cookie nor `Accept-Language`: the shell is English, and what is English in it says so
    const html = await (await request.get('/docs/usage/python-api', { headers: { 'Accept-Language': 'de', 'cookie': `${LANGUAGE_COOKIE}=de` } })).text()

    expect(html).toMatch(/<html[^>]*\slang="en"/)
    // the tags are found by what they carry, whatever the order of their attributes
    const tags = html.match(/<div\b[^>]*>/g) ?? []
    expect(tags.some(tag => tag.includes('data-testid="docs-sidebar"') && /\slang="en"/.test(tag)), 'the sidebar').toBe(true)
    expect(tags.some(tag => /\slang="en"/.test(tag) && !tag.includes('data-testid')), 'the page').toBe(true)
  })

  test('has the chrome in the pick and its own parts in English', async ({ page, context, baseURL }) => {
    await mockBackend(page, baseURL!)
    await context.addCookies([{ name: LANGUAGE_COOKIE, value: 'de', url: baseURL! }])
    await page.goto('/docs/usage/python-api')
    await expect(page.locator('html')).toHaveAttribute('lang', 'de')
    // the chrome is the pick's: the header and the footer have no `lang` of their own
    await expect(page.locator('header').first().getByRole('link', { name: messages('de').nav.meteogram }).first()).toBeVisible()
    for (const chrome of ['header', 'footer'])
      expect(await page.locator(chrome).first().evaluate(element => element.closest('[lang]')?.getAttribute('lang')), chrome).toBe('de')

    // the parts that are English say so: the heading with the text, the table of contents, the sidebar
    const languageOf = (locator: ReturnType<typeof page.locator>) => locator.first().evaluate(element => element.closest('[lang]')?.getAttribute('lang'))
    expect(await languageOf(page.getByRole('heading', { level: 1, name: 'Python API' }))).toBe('en')
    expect(await languageOf(page.getByTestId('docs-sidebar'))).toBe('en')
    expect(await languageOf(page.getByRole('navigation', { name: 'On this page' }))).toBe('en')
    // the buttons of the page and the copy button of a code block are English too, so they say nothing foreign
    expect(await languageOf(page.getByRole('button', { name: 'Copy page' }))).toBe('en')
    const copyButtons = page.getByRole('button', { name: 'Copy code to clipboard' })
    expect(await copyButtons.count()).toBeGreaterThan(0)
    expect(await languageOf(copyButtons)).toBe('en')
  })
})

test.describe('the message of a page of the documentation', () => {
  test('that it could not be copied says it is English, and so does its close button', async ({ page, context, baseURL }) => {
    await mockBackend(page, baseURL!)
    await context.addCookies([{ name: LANGUAGE_COOKIE, value: 'de', url: baseURL! }])
    await page.route(url => url.pathname === '/docs/usage/python-api.md', route => route.fulfill({ status: 500, body: 'no' }))
    await page.goto('/docs/usage/python-api')
    await expect(page.locator('html')).toHaveAttribute('lang', 'de')
    await page.getByRole('button', { name: 'Copy page' }).click()

    const text = page.locator('[data-slot="title"]', { hasText: 'The page could not be copied' })
    await expect(text).toBeVisible()
    expect(await text.evaluate(element => element.closest('[lang]')?.getAttribute('lang'))).toBe('en')
    await expect(page.getByRole('button', { name: 'Close' })).toBeVisible()
  })
})

test.describe('a 404 of the documentation', () => {
  test('follows the language that was picked, and has no English part', async ({ page, context, baseURL }) => {
    await mockBackend(page, baseURL!)
    await context.addCookies([{ name: LANGUAGE_COOKIE, value: 'de', url: baseURL! }])
    await page.goto('/docs/typo')

    // the address stays, and the page is in the pick's language as the other pages of the documentation: its text is that language's catalogue, so it is not marked English
    await expect(page).toHaveURL(/\/docs\/typo$/)
    await expect(page.locator('html')).toHaveAttribute('lang', 'de')
    await expect(page.getByRole('heading', { level: 1, name: messages('de').notFound.title })).toBeVisible()
    await expect(page.getByText(messages('de').notFound.text)).toBeVisible()
    // (the page's `main`: a dev server adds an element of its own that has a `lang`)
    await expect(page.locator('main[lang], main [lang]')).toHaveCount(0)
    expect(await page.getByRole('heading', { level: 1 }).evaluate(element => element.closest('[lang]')?.getAttribute('lang'))).toBe('de')
  })

  test('is in English where nothing was picked', async ({ page, baseURL }) => {
    await mockBackend(page, baseURL!)
    await page.goto('/docs/typo')

    await expect(page).toHaveURL(/\/docs\/typo$/)
    await expect(page.locator('html')).toHaveAttribute('lang', 'en')
    await expect(page.getByRole('heading', { level: 1, name: messages('en').notFound.title })).toBeVisible()
  })
})
