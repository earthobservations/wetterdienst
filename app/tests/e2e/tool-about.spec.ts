import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'
import { mockBackend } from './accessibility/mock-backend'
import { gotoWaitsForHydration } from './hydration'

// What a tool's About panel shows (GH-4673): the intro in the reader's language, a picture of Wikimedia Commons where one explains something, with the credit its licence
// asks for under it, and the link to the tool's page of the documentation. The picture is a file of the app itself: no request goes from the page to Wikimedia (the
// Content-Security-Policy and the privacy policy are as they were), and no `<img>` of any page names another server.

// the server's page is on the screen before the script has taken it over (GH-4668): `goto` returns when it has
gotoWaitsForHydration(test)

const TOOLS = [
  { path: '/explorer', picture: true },
  { path: '/meteogram', picture: false },
  { path: '/stripes', picture: false },
  { path: '/radar', picture: true },
  { path: '/history', picture: true },
  { path: '/map', picture: false },
  { path: '/kostra', picture: true },
  { path: '/query', picture: false },
]

for (const { path, picture } of TOOLS) {
  test(`${path}: the About panel has the intro${picture ? ', a picture with its credit' : ' and no picture'}, and asks nobody else for a file`, async ({ page, baseURL, context }) => {
    await context.addCookies([{ name: 'wd_lang_pick', value: 'en', url: baseURL! }])
    const requested: string[] = []
    page.on('request', request => requested.push(request.url()))
    await page.setViewportSize({ width: 1280, height: 900 })
    await mockBackend(page, baseURL!)
    await page.goto(path)
    await page.locator('.page-header button[aria-expanded]:not([aria-haspopup])').first().click()
    const panel = page.locator('.page-about')
    await expect(panel.getByTestId('tool-about-lead')).toBeVisible({ timeout: 20_000 })
    await expect(panel.getByTestId('tool-about-docs')).toBeVisible()
    const figure = panel.locator('figure')
    if (!picture) {
      await expect(figure).toHaveCount(0)
    }
    else {
      const img = figure.locator('img')
      await expect(img).toBeVisible()
      await img.scrollIntoViewIfNeeded()
      // loaded, from the app itself, with a text, a size and the lazy loading
      await expect.poll(() => img.evaluate((element: HTMLImageElement) => element.complete && element.naturalWidth > 0)).toBe(true)
      expect(new URL((await img.evaluate((element: HTMLImageElement) => element.currentSrc))).origin).toBe(new URL(baseURL!).origin)
      await expect(img).toHaveAttribute('loading', 'lazy')
      await expect(img).toHaveAttribute('width', /^\d+$/)
      await expect(img).toHaveAttribute('height', /^\d+$/)
      expect(((await img.getAttribute('alt')) ?? '').length).toBeGreaterThan(20)
      // the credit: the author, the licence linked to its terms and the page of the file on Commons
      const credit = figure.getByTestId('tool-about-credit')
      await expect(credit.getByRole('link', { name: 'Wikimedia Commons' })).toHaveAttribute('href', /^https:\/\/commons\.wikimedia\.org\/wiki\/File:/)
      const [licence] = await credit.getByRole('link').all()
      await expect(licence!).toHaveAttribute('href', /^https:\/\//)
      expect(((await credit.textContent()) ?? '').split(',').length).toBeGreaterThanOrEqual(3)
      // the picture is under the box of the page: no shift where it loaded
      const box = await img.boundingBox()
      expect(box!.height).toBeGreaterThan(100)
    }
    // no `<img>` of the page names another server, and the page asked none for a file
    const urlsOf = (selector: string) => page.evaluate((css) => {
      return [...document.querySelectorAll(css)].flatMap(img => [
        img.getAttribute('src'),
        ...(img.getAttribute('srcset') ?? '').split(',').map(candidate => candidate.trim().split(/\s+/)[0]),
        (img as HTMLImageElement).currentSrc,
      ]).filter((source): source is string => Boolean(source)).map(source => new URL(source, document.baseURI).href)
    }, selector)
    const origin = new URL(baseURL!).origin
    // the panel's pictures are all the app's own, in `src`, in every candidate of `srcset` and as the browser chose
    expect((await urlsOf('.page-about img')).filter(source => new URL(source).origin !== origin)).toEqual([])
    // and no `<img>` of the page is from another server but the two that the policy names (the map's tiles, a contributor's avatar), Wikimedia never
    const outside = (await urlsOf('img')).filter(source => new URL(source).origin !== origin && !source.startsWith('data:') && !source.startsWith('blob:'))
    expect(outside.filter(source => !/^https:\/\/[a-z]\.tile\.openstreetmap\.org\/|^https:\/\/avatars\.githubusercontent\.com\//.test(source))).toEqual([])
    expect(outside.filter(source => /wikimedia\.org/.test(source))).toEqual([])
    expect(requested.filter(url => !url.startsWith(baseURL!) && !url.startsWith('data:') && !url.startsWith('blob:') && !/tile\.openstreetmap\.org|avatars\.githubusercontent\.com/.test(url))).toEqual([])
    expect(requested.filter(url => /wikimedia\.org/.test(url))).toEqual([])
  })
}

test('the intro is in German for a reader of German, with the credit under the picture', async ({ page, baseURL, context }) => {
  await context.addCookies([{ name: 'wd_lang_pick', value: 'de', url: baseURL! }])
  await page.setViewportSize({ width: 1280, height: 900 })
  await mockBackend(page, baseURL!)
  await page.goto('/kostra')
  await page.locator('.page-header button[aria-expanded]:not([aria-haspopup])').first().click()
  const panel = page.locator('.page-about')
  await expect(panel.getByTestId('tool-about-lead')).toContainText('Starkregen gibt den Bemessungsregen', { timeout: 20_000 })
  await expect(panel.getByTestId('tool-about-example').locator('h2')).toHaveText('Beispiel')
  await expect(panel.getByTestId('tool-about-docs')).toHaveText('Mehr in der Dokumentation')
  await expect(panel.locator('figure img')).toHaveAttribute('alt', /Straße/)
  await expect(panel.getByTestId('tool-about-credit')).toContainText('Das Robert')
})

test('the About page lists the credit of every picture, with the licence and the page of the file', async ({ page, baseURL, context }) => {
  await context.addCookies([{ name: 'wd_lang_pick', value: 'en', url: baseURL! }])
  await mockBackend(page, baseURL!)
  await page.goto('/about')
  const list = page.getByTestId('about-pictures')
  await expect(list.locator('li')).toHaveCount(4)
  for (const tool of ['explorer', 'radar', 'history', 'kostra']) {
    const item = list.locator(`li[data-tool="${tool}"]`)
    await expect(item.getByRole('link', { name: 'Wikimedia Commons' })).toHaveAttribute('href', /^https:\/\/commons\.wikimedia\.org\/wiki\/File:/)
  }
  await expect(list.locator('li[data-tool="radar"]')).toContainText('Zonk43')
  await expect(list.locator('li[data-tool="radar"]').getByRole('link', { name: 'CC BY-SA 3.0' })).toHaveAttribute('href', 'https://creativecommons.org/licenses/by-sa/3.0/')
  await expect(list.locator('li[data-tool="history"]')).toContainText('Public domain')
})

test('the picture files are served by the app, as WebP, under the size a page should weigh', async ({ request }) => {
  const manifest = JSON.parse(readFileSync(join(import.meta.dirname, '..', '..', 'scripts', 'about-images.json'), 'utf8')) as { images: Record<string, { files: Array<{ src: string, bytes: number }> }> }
  for (const [tool, image] of Object.entries(manifest.images)) {
    for (const file of image.files) {
      const response = await request.get(file.src)
      expect(response.status(), file.src).toBe(200)
      expect(response.headers()['content-type'], tool).toBe('image/webp')
      expect((await response.body()).length, file.src).toBe(file.bytes)
    }
  }
})
