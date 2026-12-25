import { chromium } from '@playwright/test'
const S = process.argv[2]
const browser = await chromium.launch({ channel: 'chrome' })
const PORTS = { before: 4311, after: 4310 }
for (const [when, port] of Object.entries(PORTS)) {
  for (const [name, viewport, scheme] of [['desktop', { width: 1440, height: 900 }, 'light'], ['phone', { width: 390, height: 844 }, 'light'], ['dark', { width: 1440, height: 900 }, 'dark']]) {
    const context = await browser.newContext({ viewport, colorScheme: scheme })
    await context.route(url => url.hostname !== '127.0.0.1', r => r.abort())
    const page = await context.newPage()
    const go = async (path) => { await page.goto(`http://127.0.0.1:${port}${path}`, { waitUntil: 'networkidle' }); await page.addStyleTag({ content: 'header, .docs-tabbar { position: static !important }' }) }
    const shot = async (file, locator) => { await locator.scrollIntoViewIfNeeded(); await locator.screenshot({ path: `${S}/shots/${when}-${name}-${file}.png` }) }
    await go('/docs/changelog')
    await shot('words', page.locator('.docs-prose li').filter({ hasText: /\(dwd ?mosmix/ }).first())
    await go('/docs/data/provider/dwd/road/15_minutes')
    await shot('callout', page.locator('.docs-prose .docs-callout').first())
    for (const [file, path] of [['cards', '/docs/data/plausibility'], ['cards2', '/docs/usage/cli']]) {
      await go(path)
      const cards = page.locator('[data-slot="root"]:has([data-slot="linkDescription"])').last()
      await shot(file, cards)
    }
    if (name === 'desktop') {
      await go('/docs/usage/settings')
      await page.pdf({ path: `${S}/shots/${when}-settings.pdf`, format: 'A4', printBackground: true })
    }
    await context.close()
  }
}
await browser.close()
