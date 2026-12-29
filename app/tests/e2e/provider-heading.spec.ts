import type { ProvidersResponse } from '#shared/types/api'
import { expect, test } from '@playwright/test'

// The heading of a provider's page breaks no word on a phone (GH-4878): the names are the backend's, so every provider it lists is
// opened, a new one too.
for (const width of [320, 390]) {
  // Czech too: a heading is the provider's own name where the page is in its language, and CHMI's is the longest such word
  for (const [locale, prefix] of [['English', ''], ['German', '/de'], ['Czech', '/cs']]) {
    test(`breaks no word of a provider's heading at ${width} px in ${locale}`, async ({ page, request }) => {
      test.setTimeout(180_000)
      await page.setViewportSize({ width, height: 700 })
      const { providers } = await (await request.get('/api/providers')).json() as ProvidersResponse
      expect(providers.length).toBeGreaterThan(20)
      const broken: string[] = []
      for (const { provider } of providers) {
        await page.goto(`${prefix}/providers/${provider}`, { waitUntil: 'domcontentloaded' })
        const heading = page.locator('.page-title')
        await expect(heading).toBeVisible()
        // the server's page has the heading; the font it is measured in is waited for
        await page.evaluate(() => document.fonts.ready)
        broken.push(...await heading.evaluate((element, id) => {
          const node = [...element.childNodes].find(child => child.nodeType === Node.TEXT_NODE && child.textContent!.trim())!
          const found: string[] = []
          for (const word of node.textContent!.matchAll(/[^\s-]+/g)) {
            const range = document.createRange()
            range.setStart(node, word.index)
            range.setEnd(node, word.index + word[0].length)
            if (new Set([...range.getClientRects()].map(rect => Math.round(rect.top))).size > 1)
              found.push(`${id}: ${word[0]}`)
          }
          // and it stays a heading: larger than the text of the page
          if (Number.parseFloat(getComputedStyle(element).fontSize) < 18)
            found.push(`${id}: ${getComputedStyle(element).fontSize}`)
          if (document.documentElement.scrollWidth > document.documentElement.clientWidth)
            found.push(`${id}: the page is wider than the window`)
          return found
        }, provider))
      }
      expect(broken).toEqual([])
    })
  }
}
