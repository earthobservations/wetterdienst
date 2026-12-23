import type { Page } from '@playwright/test'
import { expect, test } from '@playwright/test'
import { mockBackend } from './accessibility/mock-backend'
import { copiedText, stubClipboard } from './clipboard'
import { gotoWaitsForHydration } from './hydration'

// The look of the documentation (GH-5029), where only the drawn page can tell: the colours of code against what they lie on,
// the white ground, the width of the page on a phone, and the menu that copies, shows and edits a page.

gotoWaitsForHydration(test)

test.beforeEach(async ({ page, baseURL }) => {
  await mockBackend(page, baseURL!)
})

/** The lowest contrast of a token of the page's code blocks against the block it lies in, with the token */
function worstToken(page: Page) {
  return page.evaluate(() => {
    const context = document.createElement('canvas').getContext('2d', { willReadFrequently: true })!
    const luminance = (color: string) => {
      context.clearRect(0, 0, 1, 1)
      context.fillStyle = color
      context.fillRect(0, 0, 1, 1)
      const [r, g, b] = [...context.getImageData(0, 0, 1, 1).data].slice(0, 3).map(c => c / 255).map(c => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
      return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!
    }
    let worst = { ratio: 21, token: '', count: 0 }
    let count = 0
    for (const block of document.querySelectorAll('[data-testid="docs-page"] pre')) {
      const ground = luminance(getComputedStyle(block).backgroundColor)
      for (const span of block.querySelectorAll('span')) {
        if (span.children.length || !span.textContent?.trim())
          continue
        count++
        const [high, low] = [luminance(getComputedStyle(span).color), ground].sort((x, y) => y - x)
        const ratio = (high! + 0.05) / (low! + 0.05)
        if (ratio < worst.ratio)
          worst = { ratio, token: span.textContent, count: 0 }
      }
    }
    return { ...worst, count }
  })
}

const background = (page: Page) => page.evaluate(() => getComputedStyle(document.body).backgroundColor)

for (const [scheme, ground] of [['light', 'rgb(255, 255, 255)'], ['dark', 'rgb(11, 26, 51)']] as const) {
  test.describe(`in ${scheme} mode`, () => {
    test.use({ colorScheme: scheme })

    test('has code whose every token has 4.5:1 on its block', async ({ page }) => {
      for (const path of ['/docs/usage/quickstart', '/docs/usage/restapi', '/docs/web-app/embedding']) {
        await page.goto(path)
        const worst = await worstToken(page)
        expect(worst.count, path).toBeGreaterThan(5)
        expect(worst.ratio, `${path}: ${worst.token}`).toBeGreaterThanOrEqual(4.5)
      }
    })

    test('has code in a warning that is read on the warning', async ({ page }) => {
      await page.goto('/docs/data/provider/dwd/phenology')
      const code = page.locator('.docs-callout code').first()
      const [text, ground] = await code.evaluate(element => [getComputedStyle(element).color, getComputedStyle(element).backgroundColor])
      // the page's text colour on the page's card colour
      expect([text, ground]).toEqual(scheme === 'light' ? ['rgb(11, 26, 51)', 'rgb(255, 255, 255)'] : ['rgb(255, 255, 255)', 'rgb(18, 35, 63)'])
    })

    test('lies on its own ground, and the app keeps its', async ({ page }) => {
      await page.goto('/docs/usage/quickstart')
      expect(await background(page)).toBe(ground)
      await page.goto('/glossary')
      if (scheme === 'light')
        expect(await background(page)).not.toBe(ground)
    })
  })
}

test.describe('a page printed from dark mode', () => {
  test.use({ colorScheme: 'dark' })

  test('has the light colours of code', async ({ page }) => {
    await page.goto('/docs/usage/quickstart')
    await page.emulateMedia({ media: 'print', colorScheme: 'dark' })
    const worst = await worstToken(page)
    expect(worst.ratio, worst.token).toBeGreaterThanOrEqual(4.5)
  })
})

test.describe('on a phone', () => {
  test.use({ viewport: { width: 320, height: 700 }, hasTouch: true, isMobile: false })

  test('never scrolls the page sideways', async ({ page }) => {
    for (const path of ['/docs', '/docs/usage/quickstart', '/docs/usage/restapi', '/docs/data/provider/dwd/observation', '/docs/data/parameters', '/docs/changelog', '/docs/web-app', '/docs/web-app/explorer', '/docs/web-app/embedding', '/docs/data/provider/wsv']) {
      await page.goto(path)
      expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth), path).toBeLessThanOrEqual(0)
    }
  })
})

test('underlines a link whose words are code', async ({ page }) => {
  await page.goto('/docs/data/provider/dwd/observation/hourly')
  const link = page.locator('.docs-prose td a:has(> code)').first()
  await expect(link).toHaveCSS('text-decoration-line', 'underline')
})

test.describe('the menu of a page', () => {
  test('is used by the keyboard, and gives the focus back', async ({ page }) => {
    await page.goto('/docs/usage/quickstart')
    const button = page.getByRole('button', { name: 'Copy page' })
    await button.focus()
    await page.keyboard.press('Enter')
    await expect(page.getByRole('menuitem', { name: 'Copy as Markdown' })).toBeFocused()
    await expect(page.getByRole('menuitem', { name: 'View as Markdown' })).toHaveAttribute('href', '/docs/usage/quickstart.md')
    await expect(page.getByRole('menuitem', { name: 'Edit on GitHub' })).toHaveAttribute('href', 'https://github.com/earthobservations/wetterdienst/edit/main/docs/usage/quickstart.md')
    await page.keyboard.press('Escape')
    await expect(button).toBeFocused()
  })

  test('lies above the page, which stays in reach of assistive technology', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 })
    await page.goto('/docs/data/provider/dwd/observation')
    await page.getByRole('button', { name: 'Copy page' }).click()
    for (const item of await page.getByRole('menuitem').all()) {
      // nothing of the page is drawn over an item: the point in its middle is the item's
      expect(await item.evaluate((element) => {
        const box = element.getBoundingClientRect()
        return element.contains(document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2))
      })).toBe(true)
    }
    expect(await page.getByRole('heading', { level: 1 }).evaluate(element => element.closest('[aria-hidden="true"]'))).toBeNull()
  })

  test('copies the page as Markdown', async ({ page }) => {
    await stubClipboard(page)
    await page.goto('/docs/usage/quickstart')
    await page.getByRole('button', { name: 'Copy page' }).click()
    await page.getByRole('menuitem', { name: 'Copy as Markdown' }).click()
    await expect(page.getByRole('button', { name: 'Copied' })).toBeVisible()
    expect(await copiedText(page)).toContain('# Quickstart')
  })
})
