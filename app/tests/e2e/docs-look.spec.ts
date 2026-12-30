import type { Page } from '@playwright/test'
import { expect, test } from '@playwright/test'
import { mockBackend } from './accessibility/mock-backend'
import { copiedText, stubClipboard } from './clipboard'
import { stubDocsPicture } from './docs-picture'
import { gotoWaitsForHydration } from './hydration'

// The look of the documentation (GH-5029), where only the drawn page can tell: the colours of code against what they lie on,
// the white ground, the width of the page on a phone, and the menu that copies, shows and edits a page.

gotoWaitsForHydration(test)

test.beforeEach(async ({ page, baseURL }) => {
  await mockBackend(page, baseURL!)
  await stubDocsPicture(page)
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

/**
 * Opens every page of the test in a colour mode. The stored mode is how to ask for it: Playwright's Firefox answers `light` to
 * `prefers-color-scheme` whatever `colorScheme` says
 */
function useColorMode(mode: 'light' | 'dark') {
  test.use({ colorScheme: mode })
  test.beforeEach(async ({ context }) => {
    await context.addInitScript(value => localStorage.setItem('nuxt-color-mode', value), mode)
  })
}

const background = (page: Page) => page.evaluate(() => getComputedStyle(document.body).backgroundColor)

for (const [scheme, ground] of [['light', 'rgb(255, 255, 255)'], ['dark', 'rgb(11, 26, 51)']] as const) {
  test.describe(`in ${scheme} mode`, () => {
    useColorMode(scheme)

    test('has code whose every token has 4.5:1 on its block', async ({ page }) => {
      for (const path of ['/docs/usage/quickstart', '/docs/usage/restapi', '/docs/usage/restapi/javascript', '/docs/web-app/embedding']) {
        await page.goto(path)
        await expect(page.locator('html')).toHaveClass(new RegExp(`\\b${scheme}\\b`))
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

/**
 * The contrast of the text and the icons of the page's callouts against what they lie on, the worst of each kind of callout,
 * with the four kinds Nuxt UI has on every page of them: the others are made of the one the page has
 */
function calloutContrast(page: Page) {
  return page.evaluate(() => {
    const context = document.createElement('canvas').getContext('2d', { willReadFrequently: true })!
    const paint = (layers: string[]) => {
      context.fillStyle = '#fff'
      context.fillRect(0, 0, 1, 1)
      for (const layer of layers) {
        context.fillStyle = layer
        context.fillRect(0, 0, 1, 1)
      }
      const [r, g, b] = [...context.getImageData(0, 0, 1, 1).data].slice(0, 3).map(c => c / 255).map(c => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
      return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!
    }
    const layersOf = (element: Element) => {
      const layers: string[] = []
      for (let node: Element | null = element; node; node = node.parentElement)
        layers.unshift(getComputedStyle(node).backgroundColor)
      return layers
    }
    const ratio = (element: Element, lies = element) => {
      const [high, low] = [paint([...layersOf(lies), getComputedStyle(element).color]), paint(layersOf(lies))].sort((x, y) => y - x)
      return (high! + 0.05) / (low! + 0.05)
    }
    let text = 21
    let icon = 21
    let count = 0
    for (const box of document.querySelectorAll('.docs-callout')) {
      const walker = document.createTreeWalker(box, NodeFilter.SHOW_TEXT)
      for (let node = walker.nextNode(); node; node = walker.nextNode()) {
        if (!node.textContent!.replace(/\u2060/g, '').trim())
          continue
        count++
        text = Math.min(text, ratio(node.parentElement!))
      }
      for (const svg of box.querySelectorAll('[data-slot="icon"]'))
        // the icon is painted by a mask over a background in its own colour: it lies on what is behind it
        icon = Math.min(icon, ratio(svg, svg.parentElement!))
    }
    return { text, icon, count }
  })
}

/** The classes of the callout component for each of its four colours, which a page's one kind is swapped for: the docs have no tip or caution */
async function paintCalloutAs(page: Page, color: 'info' | 'success' | 'warning' | 'error') {
  await page.evaluate((to) => {
    for (const element of document.querySelectorAll('.docs-callout, .docs-callout [data-slot="icon"]')) {
      element.setAttribute('class', element.getAttribute('class')!.replace(/-(info|success|warning|error)\b/g, `-${to}`))
    }
  }, color)
}

for (const mode of ['light', 'dark'] as const) {
  test.describe(`a callout in ${mode} mode`, () => {
    useColorMode(mode)

    test('has 4.5:1 of its text and 3:1 of its icon, of every kind, on screen and on paper', async ({ page }) => {
      for (const path of ['/docs/usage/python-api/select', '/docs/data/provider/dwd/phenology', '/docs/data/provider/nws/observation']) {
        await page.goto(path)
        await expect(page.locator('html')).toHaveClass(new RegExp(`\\b${mode}\\b`))
        // the callout and its icon fade from one colour to the other, which a reading in between is not to see
        await page.addStyleTag({ content: '* { transition: none !important }' })
        for (const media of ['screen', 'print'] as const) {
          await page.emulateMedia({ media, colorScheme: mode })
          for (const color of ['info', 'success', 'warning', 'error'] as const) {
            await paintCalloutAs(page, color)
            const { text, icon, count } = await calloutContrast(page)
            expect(count, path).toBeGreaterThan(0)
            expect(text, `${path} ${media} ${color}`).toBeGreaterThanOrEqual(4.5)
            expect(icon, `${path} ${media} ${color}`).toBeGreaterThanOrEqual(3)
          }
        }
      }
    })
  })
}

test.describe('a page printed from dark mode', () => {
  useColorMode('dark')

  test('has the light colours of code', async ({ page }) => {
    await page.goto('/docs/usage/quickstart')
    await expect(page.locator('html')).toHaveClass(/\bdark\b/)
    await page.emulateMedia({ media: 'print', colorScheme: 'dark' })
    const worst = await worstToken(page)
    expect(worst.ratio, worst.token).toBeGreaterThanOrEqual(4.5)
  })
})

test.describe('on a phone', () => {
  test.use({ viewport: { width: 320, height: 700 }, hasTouch: true, isMobile: false })

  test('never scrolls the page sideways', async ({ page }) => {
    for (const path of ['/docs', '/docs/usage/quickstart', '/docs/usage/restapi', '/docs/data/provider/dwd/observation', '/docs/data/parameters', '/docs/changelog', '/docs/web-app', '/docs/web-app/explorer', '/docs/web-app/embedding', '/docs/data/provider/imgw', '/docs/data/overview', '/docs/usage/warnings', '/docs/usage/python-api']) {
      await page.goto(path)
      expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth), path).toBeLessThanOrEqual(0)
    }
  })
})

test('keeps the lines of a recorded output whole, in a box that scrolls sideways', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 800 })
  await page.goto('/docs/usage/python-api')
  // the build of the suite has no recorded outputs, so a block of the page is made one, with a line of a table
  const block = page.locator('.docs-prose .docs-code').first()
  const pre = block.locator('pre')
  await block.evaluate((element) => {
    element.classList.add('docs-output')
    element.querySelector('pre code')!.textContent = `│ ${'─'.repeat(40)} ┆ ${'value '.repeat(20)}│`
  })
  await expect(pre).toHaveCSS('white-space', 'pre')
  expect(await pre.evaluate(element => element.scrollWidth > element.clientWidth)).toBe(true)
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0)
  // paper cannot scroll
  await page.emulateMedia({ media: 'print' })
  await expect(pre).toHaveCSS('white-space', 'pre-wrap')
  expect(await pre.evaluate(element => element.scrollWidth - element.clientWidth)).toBeLessThanOrEqual(1)
})

test('shows the title a link names, below the table of contents of a narrow window', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 800 })
  await page.goto('/docs/usage/quickstart#quickstart')
  await expect.poll(() => page.locator('[data-testid="docs-page"] h1').evaluate((title) => {
    const { left, top, height } = title.getBoundingClientRect()
    return title.contains(document.elementFromPoint(left + 5, top + height / 2))
  })).toBe(true)
})

test('underlines a link whose words are code', async ({ page }) => {
  // a table written by hand: a build without the generated pages has no parameter table
  await page.goto('/docs/usage/restapi/partial-answers')
  const link = page.locator('.docs-prose td a:has(> code)').first()
  await expect(link).toHaveCSS('text-decoration-line', 'underline')
})

/** The words of inline code with a hyphen that lie on two lines although the line could hold them, the tints with nothing in them, and the sideways scroll of the page */
function brokenWords(page: Page) {
  return page.evaluate(() => {
    const broken: string[] = []
    let words = 0
    let empty = 0
    for (const code of document.querySelectorAll('.docs-prose :not(pre) > code')) {
      // a tint of the code's padding alone, left at the end of a line
      empty += [...code.getClientRects()].filter(rect => rect.width < 11).length
      let block = code.parentElement!
      while (getComputedStyle(block).display.startsWith('inline'))
        block = block.parentElement!
      const { paddingLeft, paddingRight } = getComputedStyle(block)
      // a table's column grows with its short words, so none of those is too wide for it; a longer one breaks there
      const table = !!code.closest('table')
      const own = getComputedStyle(code)
      const line = table ? Infinity : block.clientWidth - [paddingLeft, paddingRight, own.paddingLeft, own.paddingRight].reduce((sum, side) => sum + Number.parseFloat(side), 0)
      const range = document.createRange()
      // where each character of the code is, over its text nodes
      const at: [Node, number][] = []
      const walker = document.createTreeWalker(code, NodeFilter.SHOW_TEXT)
      for (let node = walker.nextNode(); node; node = walker.nextNode()) {
        for (let i = 0; i < node.textContent!.length; i++) at.push([node, i])
      }
      for (const match of code.textContent!.matchAll(/\S*-\S*/g)) {
        if (match[0].length > (table ? 20 : 72))
          continue
        words++
        const [first, last] = [at[match.index]!, at[match.index + match[0].length - 1]!]
        range.setStart(first[0], first[1])
        range.setEnd(last[0], last[1] + 1)
        const rects = [...range.getClientRects()].filter(rect => rect.width > 0)
        const width = rects.reduce((sum, rect) => sum + rect.width, 0)
        if (width < line && new Set(rects.map(rect => Math.round(rect.top))).size > 1)
          broken.push(match[0])
      }
    }
    return { broken, words, empty, sideways: document.documentElement.scrollWidth - document.documentElement.clientWidth }
  })
}

/** The words of inline code cut inside a part, at a point where the browser had no sign to break at, in lines that hold the part */
function cutParts(page: Page) {
  return page.evaluate(() => {
    const cut: string[] = []
    for (const code of document.querySelectorAll('.docs-prose :not(pre) > code')) {
      if (code.closest('table'))
        continue
      let block = code.parentElement!
      while (getComputedStyle(block).display.startsWith('inline'))
        block = block.parentElement!
      const { paddingLeft, paddingRight } = getComputedStyle(block)
      const own = getComputedStyle(code)
      const line = block.clientWidth - [paddingLeft, paddingRight, own.paddingLeft, own.paddingRight].reduce((sum, side) => sum + Number.parseFloat(side), 0)
      const range = document.createRange()
      const at: [Node, number][] = []
      const walker = document.createTreeWalker(code, NodeFilter.SHOW_TEXT)
      for (let node = walker.nextNode(); node; node = walker.nextNode()) {
        for (let i = 0; i < node.textContent!.length; i++) at.push([node, i])
      }
      // the words that are held together: a longer one keeps the browser's own places to break (`LONGEST_WORD`)
      const long = [...code.textContent!.matchAll(/\S{73,}/g)]
      for (const match of code.textContent!.matchAll(/[\p{L}\p{N}]+[^\p{L}\p{N}\s]?|[^\p{L}\p{N}\s]/gu)) {
        if (long.some(word => match.index >= word.index && match.index < word.index + word[0].length))
          continue
        const [first, last] = [at[match.index]!, at[match.index + match[0].length - 1]!]
        range.setStart(first[0], first[1])
        range.setEnd(last[0], last[1] + 1)
        const rects = [...range.getClientRects()].filter(rect => rect.width > 0)
        const width = rects.reduce((sum, rect) => sum + rect.width, 0)
        // a part and the sign after it, shorter than the line, on two lines
        if (width < line && new Set(rects.map(rect => Math.round(rect.top))).size > 1)
          cut.push(match[0])
      }
    }
    return cut
  })
}

for (const width of [320, 360, 390, 430]) {
  test(`cuts a long word of inline code at its signs, not inside a part, at ${width} px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 })
    // the MOSMIX elements and DMI's pages have names of `_` alone that are wider than a phone's line
    for (const path of ['/docs/usage/concepts', '/docs/usage/interpolation/method', '/docs/usage/station_history', '/docs/data/provider/dwd/mosmix/elements', '/docs/data/provider/dmi/observation']) {
      await page.goto(path)
      expect(await cutParts(page), path).toEqual([])
    }
  })
}

// the block of a tab is narrower than the page's text
test('cuts a long word of inline code at its signs in a tab of the home', async ({ page }) => {
  await page.setViewportSize({ width: 412, height: 800 })
  await page.goto('/docs')
  await page.getByRole('tab', { name: 'MCP' }).click()
  expect(await cutParts(page)).toEqual([])
})

// 20 px is a browser set to larger text
for (const [width, size] of [[1440, 16], [430, 16], [390, 16], [360, 16], [320, 16], [390, 20]] as const) {
  test(`breaks a word of inline code only where the line cannot hold it, at ${width} px and ${size} px text`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 })
    for (const path of ['/docs/usage/restapi', '/docs/usage/warnings', '/docs/usage/quickstart']) {
      await page.goto(path)
      await page.addStyleTag({ content: `html { font-size: ${size}px }` })
      const { broken, words, empty, sideways } = await brokenWords(page)
      expect(words, path).toBeGreaterThan(0)
      expect(broken, path).toEqual([])
      expect(empty, path).toBe(0)
      expect(sideways, path).toBeLessThanOrEqual(0)
    }
  })
}

/** Where the lines of the shell samples of a page break inside a word: the characters before each such break */
function shellBreaks(page: Page) {
  return page.evaluate(() => {
    const found: string[] = []
    for (const pre of document.querySelectorAll('.docs-prose pre.language-bash')) {
      for (const line of pre.querySelectorAll('.line')) {
        // no line of the sample starts with an empty one, its indentation left alone
        const text = line.textContent!
        const range = document.createRange()
        const start = document.createTreeWalker(line, NodeFilter.SHOW_TEXT)
        for (let node = start.nextNode() as Text | null, at = 0; node; node = start.nextNode() as Text | null) {
          if (text.search(/\S/) >= at && text.search(/\S/) < at + node.length) {
            range.setStart(node, text.search(/\S/) - at)
            range.setEnd(node, text.search(/\S/) - at + 1)
            if (range.getClientRects()[0]!.top - line.getBoundingClientRect().top > 8)
              found.push('(empty line)')
            break
          }
          at += node.length
        }
        const walker = document.createTreeWalker(line, NodeFilter.SHOW_TEXT)
        let top: number | null = null
        let before = ''
        for (let node = walker.nextNode() as Text | null; node; node = walker.nextNode() as Text | null) {
          for (let at = 0; at < node.length; at++) {
            const range = document.createRange()
            range.setStart(node, at)
            range.setEnd(node, at + 1)
            const box = range.getClientRects()[0]
            if (box && !/\s/.test(node.data[at]!)) {
              if (top !== null && box.top > top + 8 && !/\s$/.test(before))
                found.push(before.slice(before.lastIndexOf(' ') + 1))
              top = box.top
            }
            before += node.data[at]
          }
        }
      }
    }
    return found
  })
}

for (const width of [320, 390]) {
  test.describe(`a shell sample at ${width} px`, () => {
    test.use({ viewport: { width, height: 700 } })
    // one page with short options, one with an option name longer than the line
    for (const path of ['/docs/usage/cli/read', '/docs/usage/interpolation/answers']) {
      test(`breaks between words, or after a sign of a word wider than the line, and is the text as written (${path})`, async ({ page, request }) => {
        await page.goto(path)
        const blocks = page.locator('.docs-prose pre.language-bash')
        await expect(blocks.first().locator('.docs-word').first()).toBeAttached()
        const inside = await shellBreaks(page)
        // never inside an option's two hyphens or right after them, and only after `/`, `_`, `=`, `,`, `.`, `[` or a hyphen within a name
        expect(inside.filter(before => !/(?:[/_=,.[]|[^-]-)$/.test(before))).toEqual([])
        // a browser's search finds the words of a command together
        expect(await page.evaluate(() => (window as unknown as { find: (text: string) => boolean }).find('wetterdienst '))).toBe(true)
        expect(await blocks.evaluateAll(all => all.filter(pre => pre.scrollWidth > pre.clientWidth + 1).length)).toBe(0)
        // what the copy button takes is the block's text, which is the sample of the page's Markdown, character for character
        const markdown = await (await request.get(`${path}.md`)).text()
        const written = [...markdown.matchAll(/^```bash\n([\s\S]*?)^```$/gm)].map(match => match[1]!.trimEnd())
        expect(written.length).toBeGreaterThan(0)
        const drawn = await blocks.evaluateAll(all => all.map(pre => pre.textContent!.trimEnd()))
        for (const sample of written)
          expect(drawn).toContain(sample)
      })
    }
  })
}

test('has one line between two options that stand in parts of their own', async ({ page }) => {
  await page.goto('/docs/usage/cli/select')
  const found = await page.locator('.docs-prose .docs-parameters + .docs-parameters').evaluateAll(parts => parts.map((part) => {
    const above = part.previousElementSibling!.querySelector(':scope > ul')!
    const below = part.querySelector(':scope > ul')!
    // Firefox lays lines out in fractions of a pixel
    const gap = Math.abs(below.getBoundingClientRect().top - above.getBoundingClientRect().bottom)
    return [gap < 0.5, getComputedStyle(above).borderBottomWidth]
  }))
  expect(found.length).toBeGreaterThan(0)
  expect(found).toEqual(found.map(() => [true, '0px']))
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
