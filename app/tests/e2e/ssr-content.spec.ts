import { expect, test } from '@playwright/test'

// What the server sends (GH-4668): the pages are rendered on the server, so a crawler that runs no script reads their text in the HTML. The acceptance
// is the issue's: a fetch with Googlebot's user agent has at least 300 words of visible text on every content page, under a real `<h1>` with `<h2>`
// sections, and a tool's page has its intro in it. Nothing here runs a script: the HTML is read as it comes, which is what a crawler's first fetch is.

const GOOGLEBOT = { 'User-Agent': 'Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)' }
/** The words a content page has in its `<main>` at least, the issue's */
const MIN_WORDS = 300
/** The words of the intro of a tool, which the issue puts at about 150 to 300 (the files have up to 560 with the example and the questions) */
const MIN_INTRO_WORDS = 150

/** The text of an HTML fragment that a reader sees: no script, style, template or comment, no `noscript` (a reader with a script does not see it), no element a style hides */
function visibleText(fragment: string): string {
  let text = fragment
    .replace(/<!--[\s\S]*?-->/g, ' ')
    .replace(/<(script|style|template|noscript)\b[\s\S]*?<\/\1>/gi, ' ')
  // an element that a style hides (`display:none`, the About panel of a tool until it is opened): the elements here are not nested in one another
  text = text.replace(/<(div|aside|section)\s[^>]*style="[^"]*display:\s*none[^"]*"[^>]*>[\s\S]*?<\/\1>/gi, ' ')
  return text.replace(/<[^>]+>/g, ' ').replace(/&#?\w+;/g, ' ').replace(/\s+/g, ' ').trim()
}

function wordsOf(text: string): number {
  return text.split(' ').filter(word => /[\p{L}\p{N}]/u.test(word)).length
}

/** What is inside `<main>` of a page */
function mainOf(html: string): string {
  const match = /<main(?:\s[^>]*)?>([\s\S]*)<\/main>/.exec(html)
  expect(match, 'the page has a <main>').not.toBeNull()
  return match![1]!
}

/** The levels of the headings of the fragment, in the order of the page */
function headingLevels(fragment: string): number[] {
  return [...fragment.replace(/<(script|style|template|noscript)\b[\s\S]*?<\/\1>/gi, ' ').matchAll(/<h([1-6])\b/g)].map(match => Number(match[1]))
}

/** The structure of a page: one `<h1>` first, at least one `<h2>`, and no level skipped on the way down (a page of the documentation has the sidebar's headings before its own: its order is the layout's, GH-4653) */
function expectHeadings(levels: number[], where: string, minimumH2 = 1, ordered = true) {
  expect(levels.filter(level => level === 1), `${where}: one h1`).toHaveLength(1)
  expect(levels.filter(level => level === 2).length, `${where}: sections`).toBeGreaterThanOrEqual(minimumH2)
  if (!ordered)
    return
  expect(levels[0], `${where}: the h1 is first`).toBe(1)
  levels.forEach((level, index) => {
    if (index > 0)
      expect(level, `${where}: heading ${index + 1} does not skip a level (${levels.join(',')})`).toBeLessThanOrEqual(levels[index - 1]! + 1)
  })
}

async function fetchPage(request: import('@playwright/test').APIRequestContext, path: string) {
  const response = await request.get(path, { headers: GOOGLEBOT })
  expect(response.status(), path).toBe(200)
  return response.text()
}

// the content pages of the issue; the legal notice is a short text by its nature (an address, an e-mail and a register entry) and has a lower bound of its own
const CONTENT_PAGES = ['/', '/about', '/methods', '/glossary', '/measurement', '/providers', '/api', '/datenschutz']
const LEGAL_NOTICE_WORDS = 100

test.describe('the content pages', () => {
  for (const path of CONTENT_PAGES) {
    test(`${path} has at least ${MIN_WORDS} words of visible text and a heading structure`, async ({ request }) => {
      const html = await fetchPage(request, path)
      const main = mainOf(html)

      expect(wordsOf(visibleText(main)), `${path}: words in <main>`).toBeGreaterThanOrEqual(MIN_WORDS)
      expectHeadings(headingLevels(main), path)
      // nothing the page says is waiting for a script: no spinner stands in the place of its text
      expect(main, `${path}: nothing is still loading`).not.toContain('aria-busy="true"')
      // a crawler sends no language: the page is English, and says so
      expect(html).toMatch(/<html\s(?:[^>]*\s)?lang="en"/)
    })
  }

  test('/impressum says its text, under a heading, with no script', async ({ request }) => {
    const html = await fetchPage(request, '/impressum')
    const main = mainOf(html)

    expect(wordsOf(visibleText(main))).toBeGreaterThanOrEqual(LEGAL_NOTICE_WORDS)
    expectHeadings(headingLevels(main), '/impressum')
  })

  test('has the same text for a crawler and for a visitor: the head says what the body does', async ({ request }) => {
    const html = await fetchPage(request, '/about')

    expect(html).toContain('<title>About - Wetterdienst</title>')
    expect(html).toMatch(/<h1[^>]*>\s*About\s*<\/h1>/)
    // each tag of the head once (the page's own render and the server's are one)
    expect(html.match(/<meta name="description"/g)).toHaveLength(1)
    expect(html.match(/<meta property="og:title"/g)).toHaveLength(1)
    expect(html.match(/<link[^>]*rel="canonical"/g)).toHaveLength(1)
  })
})

// Real links in the HTML of every page (GH-4668): the header's tabs, the footer and the way back are `<a href>` in what the server sends, whatever the width of the
// window the script measures later, so a crawler and a reader with no script can follow them.
test.describe('the links of the shell', () => {
  const TOOL_LINKS = ['/meteogram', '/explorer', '/stripes', '/radar', '/climate', '/compare', '/history', '/map', '/kostra', '/query']
  const hrefsOf = (fragment: string) => [...fragment.matchAll(/<a\s[^>]*href="([^"]+)"/g)].map(match => match[1]!)

  // the documentation has a header of its own (GH-5029); the app's tools are in the tab bar of its narrow layout, which the server writes
  test('a page of the documentation has its parts in its header, the way back to the app, and the tools as links', async ({ request }) => {
    const html = await fetchPage(request, '/docs/usage/python-api')
    const header = /<header\s[^>]*class="app-header docs-header"[\s\S]*?<\/header>/.exec(html)

    expect(hrefsOf(header![0])).toEqual(expect.arrayContaining(['/', '/docs', '/docs/usage/quickstart', '/docs/data', '/docs/usage/python-api', '/docs/web-app']))
    expect(hrefsOf(html)).toEqual(expect.arrayContaining(TOOL_LINKS))
  })

  for (const path of ['/', '/about', '/providers/dwd', '/explorer']) {
    test(`${path} has the tools in its header and the pages in its footer as links`, async ({ request }) => {
      const html = await fetchPage(request, path)
      const header = /<header\s[^>]*class="app-header"[\s\S]*?<\/header>/.exec(html)
      const footer = /<footer\s[^>]*class="app-footer[\s\S]*?<\/footer>/.exec(html)

      expect(header, `${path}: the header`).not.toBeNull()
      expect(hrefsOf(header![0])).toEqual(expect.arrayContaining(['/', ...TOOL_LINKS]))
      expect(footer, `${path}: the footer`).not.toBeNull()
      expect(hrefsOf(footer![0])).toEqual(expect.arrayContaining(['/about', '/providers', '/glossary', '/api', '/impressum']))
      // a visitor with no script sees the tabs (they are hidden until the script has measured them) and the page's summary in the page's frame
      expect(html).toContain('.app-nav-pending{visibility:visible}')
      expect(html).toContain('class="noscript-summary"')
    })
  }

  test('a provider\'s page has its way back as a link', async ({ request }) => {
    const main = mainOf(await fetchPage(request, '/providers/dwd'))

    expect(hrefsOf(main)).toContain('/providers')
  })
})

test.describe('the pages of the providers', () => {
  test('each has at least 300 words of its own, with its licence, its credit line and links to open it', async ({ request }) => {
    const answer = await (await request.get('/api/providers')).json() as { providers: Array<{ provider: string, name_english: string, license: { name: string } | null, attribution: string | null, networks: Array<{ network: string, kind: string, auth: boolean, configured: boolean }> }> }
    expect(answer.providers.length).toBeGreaterThan(15)
    const texts = new Map<string, string>()

    for (const provider of answer.providers) {
      const path = `/providers/${provider.provider}`
      const html = await fetchPage(request, path)
      const main = mainOf(html)
      const text = visibleText(main)

      expect(wordsOf(text), `${path}: words`).toBeGreaterThanOrEqual(MIN_WORDS)
      expectHeadings(headingLevels(main), path, 3)
      expect(text, `${path}: the name`).toContain(provider.name_english)
      if (provider.license)
        expect(text, `${path}: the licence`).toContain(provider.license.name)
      if (provider.attribution)
        expect(text, `${path}: the credit line`).toContain(provider.attribution)
      // the networks: their coverage is in the page (a resolution is a word of it), and the explorer is a link where it is offered
      for (const network of provider.networks.filter(entry => ['observation', 'forecast', 'derived'].includes(entry.kind))) {
        expect(main, `${path}: ${network.network} coverage`).toContain(`data-network="${network.network}"`)
        expect(main, `${path}: ${network.network} is not still loading`).not.toContain('aria-busy="true"')
        if (!network.auth || network.configured)
          expect(main, `${path}: link to the explorer`).toContain(`href="/explorer?provider=${provider.provider}&amp;network=${network.network}"`)
        expect(main, `${path}: link to the coverage as JSON`).toContain(`href="/api/coverage?provider=${provider.provider}&amp;network=${network.network}"`)
      }
      texts.set(path, text)
    }
    // unique: no two providers have the same page
    expect(new Set(texts.values()).size).toBe(texts.size)
  })

  test('an id the backend does not have is a 404, not a page with an error on it', async ({ request }) => {
    const response = await request.get('/providers/there-is-no-such-provider', { headers: GOOGLEBOT })
    expect(response.status()).toBe(404)
  })
})

test.describe('the tools', () => {
  const TOOLS = ['/explorer', '/meteogram', '/stripes', '/history', '/map', '/radar', '/kostra', '/query']

  for (const path of TOOLS) {
    test(`${path} has its intro in the page, and the tool itself is the browser's`, async ({ request }) => {
      const html = await fetchPage(request, path)
      const main = mainOf(html)
      const about = /<div[^>]*data-testid="page-about"[^>]*>([\s\S]*?)<\/div>\s*<\/header>/.exec(main)

      expect(about, `${path}: the About panel is in the page`).not.toBeNull()
      // the panel is there for a crawler and shut for a reader until the button opens it
      expect(about![0]).toMatch(/style="display:\s*none/)
      expect(wordsOf(visibleText(about![1]!.replace(/style="[^"]*"/g, ''))), `${path}: words of the intro`).toBeGreaterThanOrEqual(MIN_INTRO_WORDS)
      // what the intro is made of: the example with a link that opens the tool, the questions, the link to the documentation
      expect(about![1]).toContain('data-testid="tool-about-example"')
      expect(about![1]).toContain('data-testid="tool-about-faq"')
      expect(about![1]).toContain('data-testid="tool-about-docs"')
      expectHeadings(headingLevels(main), path)
      // the tool is drawn by the browser: the server's page has the place held, no half of a tool
      expect(main).toContain('data-testid="tool-loading"')
    })
  }
})

test.describe('the documentation', () => {
  for (const path of ['/docs', '/docs/usage/python-api', '/docs/usage/restapi', '/docs/data/provider/dwd', '/docs/web-app/explorer']) {
    test(`${path} has its text in the page`, async ({ request }) => {
      const html = await fetchPage(request, path)
      const main = mainOf(html)

      expect(wordsOf(visibleText(main)), `${path}: words in <main>`).toBeGreaterThanOrEqual(MIN_WORDS)
      expectHeadings(headingLevels(main), path, 1, false)
    })
  }
})
