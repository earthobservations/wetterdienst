import type { Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'
import { ApiFailure, mockBackend } from './accessibility/mock-backend'
import { copiedText, stubClipboard } from './clipboard'
import { gotoWaitsForHydration } from './hydration'

// The Share control of the tools (GH-4786, GH-5128): in the head of each tool beside About, one press hands on the link of the view as the address of the
// page holds it: copied with a mouse, through the device's share sheet on a touch screen. The address of a tool's picture is with the tool. The backend is the
// accessibility spec's mock.

// the server's page is on the screen before the script has taken it over (GH-4668): `goto` returns when it has
gotoWaitsForHydration(test)

const locale = (code: string) => JSON.parse(readFileSync(fileURLToPath(new URL(`../../i18n/locales/${code}.json`, import.meta.url)), 'utf-8'))
const en = locale('en')

async function open(page: Page, baseURL: string, path: string, language = 'en') {
  await page.context().addCookies([{ name: 'wd_lang_pick', value: language, url: baseURL }])
  await mockBackend(page, baseURL)
  await page.goto(path)
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
}

/** The words of a toast (its visible title or description: the announcer's copy of them is hidden) */
const toastText = (page: Page, text: string) => page.locator('[data-slot="title"], [data-slot="description"]').filter({ hasText: text })

const clipboard = copiedText

/** A share sheet that records what it is given; `cancel` closes it as a reader does */
async function stubShare(page: Page, cancel = false) {
  await page.addInitScript((cancelled) => {
    (window as unknown as { shared: unknown[] }).shared = []
    Object.defineProperty(navigator, 'share', {
      configurable: true,
      value: async (data: ShareData) => {
        (window as unknown as { shared: unknown[] }).shared.push(data)
        if (cancelled)
          throw new DOMException('closed', 'AbortError')
      },
    })
  }, cancel)
}
const shared = (page: Page) => page.evaluate(() => (window as unknown as { shared: unknown[] }).shared)

/** Every tool that has the button */
const TOOLS = ['/explorer', '/meteogram', '/stripes', '/history', '/compare', '/map', '/kostra', '/compare']

test.describe('on a wide screen', () => {
  test.use({ viewport: { width: 1280, height: 900 } })
  test.beforeEach(async ({ page }) => {
    await stubClipboard(page)
    // Chrome on a desktop has a share sheet (`navigator.share`), Firefox has none: the tests that do not name it are those of a browser without
    await page.addInitScript(() => Object.defineProperty(navigator, 'share', { configurable: true, value: undefined }))
  })

  test('copies the address of the Explorer as it is, and says so', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/explorer?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&stations=00011&mode=station')
    const share = page.getByTestId('share-button')
    await expect(share).toHaveText(en.share.button)
    // beside About, in the row of the head's actions
    const about = page.getByRole('button', { name: en.explorer.aboutButton })
    const [shareBox, aboutBox] = [await share.boundingBox(), await about.boundingBox()]
    expect(Math.abs(shareBox!.y - aboutBox!.y)).toBeLessThan(8)
    expect(shareBox!.x).toBeLessThan(aboutBox!.x)
    await share.click()
    await expect(toastText(page, en.share.linkCopied)).toBeVisible()
    // the link is what the address bar holds at the press
    expect(await clipboard(page)).toBe(page.url())
    expect(await clipboard(page)).toContain('stations=00011')
    // the control is where it was: the focus stays on it
    await expect(share).toBeFocused()
  })

  for (const path of ['/explorer', '/meteogram', '/stripes', '/history', '/compare', '/map', '/kostra']) {
    test(`${path}: is in the head, right of the title, as in every tool whose view the address holds`, async ({ page, baseURL }) => {
      await open(page, baseURL!, path)
      const share = page.getByTestId('share-button')
      await expect(share).toBeVisible()
      const [shareBox, titleBox] = [await share.boundingBox(), await page.getByRole('heading', { level: 1 }).boundingBox()]
      expect(shareBox!.x).toBeGreaterThan(titleBox!.x + titleBox!.width - 1)
    })
  }

  // the tools that keep nothing in the address have none, as a link would not be what is on the screen
  for (const path of ['/radar', '/query']) {
    test(`${path}: has none`, async ({ page, baseURL }) => {
      await open(page, baseURL!, path)
      await expect(page.getByTestId('share-button')).toHaveCount(0)
    })
  }

  for (const path of TOOLS) {
    test(`${path}: one press copies the link with a mouse, though the browser has a share sheet`, async ({ page, baseURL }) => {
      await stubShare(page)
      await open(page, baseURL!, path)
      const share = page.getByTestId('share-button')
      await expect(share).not.toHaveAttribute('aria-haspopup')
      await share.click()
      await expect(toastText(page, en.share.linkCopied)).toBeVisible()
      expect(await clipboard(page)).toBe(page.url())
      expect(await shared(page)).toEqual([])
      await expect(page.getByRole('menuitem')).toHaveCount(0)
    })
  }

  test('copies the address of the stripes\' picture from the download menu, once they are drawn', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/stripes?station=00011&kind=temperature')
    await page.getByRole('button', { name: 'Show', exact: true }).click()
    await expect(page.locator('.sc-canvas[data-drawn="true"] svg').first()).toBeVisible()
    const download = page.getByRole('button', { name: en.stripes.downloadImage })
    await download.focus()
    await page.keyboard.press('Enter')
    await expect(page.getByRole('menuitem')).toHaveText([en.stripes.downloadPng, en.stripes.downloadJpg, en.stripes.downloadSvg, en.share.copyImage])
    await page.getByRole('menuitem', { name: en.share.copyImage }).click()
    await expect(toastText(page, en.share.imageCopied)).toBeVisible()
    expect(await clipboard(page)).toBe(`${baseURL}/stripes.svg?station=00011`)
    // the list is closed and the focus is on the button that opened it
    await expect(download).toBeFocused()
  })

  test('copies the address of the forecast\'s picture with the icon beside the widget\'s, once the forecast is loaded', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/meteogram?station=10147')
    const copy = page.getByTestId('copy-image-address')
    await expect(copy).toHaveAccessibleName(en.share.copyForecastImage)
    await copy.click()
    await expect(toastText(page, en.share.imageCopied)).toBeVisible()
    expect(await clipboard(page)).toBe(`${baseURL}/meteogram.svg?station=10147`)
  })

  test('keeps the longest entry of the stripes\' download menu in the window of a phone with large text', async ({ page, baseURL }) => {
    await page.setViewportSize({ width: 360, height: 800 })
    await open(page, baseURL!, '/stripes?station=00011&kind=temperature&variant=bars', 'es')
    await page.addStyleTag({ content: 'html { font-size: 200% }' })
    await page.getByRole('button', { name: locale('es').common.fetch, exact: true }).click()
    await page.getByRole('button', { name: locale('es').stripes.downloadImage }).click()
    const label = page.getByRole('menuitem', { name: locale('es').share.copyStripesImage }).locator('[data-slot="itemLabel"]')
    await expect(label).toBeVisible()
    const box = (await label.boundingBox())!
    expect(box.x).toBeGreaterThanOrEqual(0)
    expect(box.x + box.width).toBeLessThanOrEqual(360)
    expect(await label.evaluate(element => element.scrollWidth - element.clientWidth)).toBeLessThanOrEqual(0)
  })

  test('keeps the forecast\'s two icons together where the head of the card wraps', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/meteogram?station=10147')
    const widget = page.locator('a[href*="/widget?station="]')
    const copy = page.getByTestId('copy-image-address')
    await expect(copy).toBeVisible()
    for (let width = 320; width <= 620; width += 5) {
      await page.setViewportSize({ width, height: 800 })
      await expect.poll(async () => Math.abs((await widget.boundingBox())!.y - (await copy.boundingBox())!.y), { message: `at ${width} px` }).toBeLessThan(2)
    }
  })

  test('copies the address of the warnings\' badge under the warnings of the place on the Map, and has none with the warnings off', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/map?warnings=1&lat=53.5500&lon=9.9900')
    const copy = page.getByTestId('copy-image-address')
    await expect(copy).toHaveText(en.share.copyWarningsImage)
    await copy.click()
    await expect(toastText(page, en.share.imageCopied)).toBeVisible()
    expect(await clipboard(page)).toMatch(new RegExp(`^${baseURL}/warnings\\.svg\\?lat=53\\.5500&lon=9\\.9900$`))
    await page.getByTestId('map-warnings-chip').click()
    await expect(copy).toHaveCount(0)
  })

  test('has no badge address on the Map while there are no warnings of the place to put it under: the station list failed', async ({ page, baseURL }) => {
    await stubShare(page)
    await page.context().addCookies([{ name: 'wd_lang_pick', value: 'en', url: baseURL! }])
    await mockBackend(page, baseURL!, { stations: () => new ApiFailure(503, 'busy') })
    await page.goto('/map?warnings=1&lat=53.5500&lon=9.9900')
    await expect(page.getByTestId('map-failure')).toBeVisible({ timeout: 30_000 })
    await expect(page.getByTestId('copy-image-address')).toHaveCount(0)
  })

  // outside DWD's area the panel shows no warnings for the place, and there is no badge of them to copy
  test('has no badge address on the Map for a place with no warnings shown, outside DWD\'s area', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/map?warnings=1&lat=48.8000&lon=2.3000')
    await expect(page.getByTestId('map-none-near').or(page.getByTestId('map-station-name'))).toBeVisible()
    await expect(page.getByTestId('copy-image-address')).toHaveCount(0)
  })

  test('the Heavy rainfall\'s link has the point, which the address does not have for a position, and says it holds the position', async ({ page, baseURL, context }) => {
    await context.grantPermissions(['geolocation'], { origin: baseURL! })
    await context.setGeolocation({ latitude: 50.7313, longitude: 13.7516 })
    await open(page, baseURL!, '/kostra')
    await page.getByTestId('use-my-location-button').click()
    await expect(page.getByTestId('kostra-table')).toBeVisible()
    expect(new URL(page.url()).search).toBe('')
    await page.getByTestId('share-button').click()
    await expect(toastText(page, en.share.linkCopiedPosition)).toBeVisible()
    expect(new URL(await clipboard(page)).search).toMatch(/^\?lat=[\d.]+&lon=[\d.]+$/)
  })
})

// a phone's width and the longest words: the control is an icon beside the ⓘ, in the row of the title, and the page does not scroll sideways
for (const [language, width] of [['en', 390], ['de', 320], ['lb', 320]] as const) {
  test.describe(`on a ${width} px screen in ${language}`, () => {
    test.use({ viewport: { width, height: 800 }, hasTouch: true })

    for (const path of ['/explorer', '/meteogram', '/stripes', '/history', '/compare', '/map', '/kostra']) {
      test(`${path}: is an icon of 44 px beside the ⓘ, in the row of the title`, async ({ page, baseURL }) => {
        await open(page, baseURL!, path, language)
        const share = page.getByTestId('share-button')
        const info = page.getByTestId('page-info')
        await expect(share).toBeVisible()
        await expect(share).toHaveAccessibleName(locale(language).share.button)
        const [shareBox, infoBox, titleBox] = [await share.boundingBox(), await info.boundingBox(), await page.getByRole('heading', { level: 1 }).boundingBox()]
        expect(shareBox!.width).toBeGreaterThanOrEqual(44)
        expect(shareBox!.height).toBeGreaterThanOrEqual(44)
        // beside the ⓘ: the same row, after it; the title's own first line is in that row too
        expect(Math.abs(shareBox!.y - infoBox!.y)).toBeLessThan(4)
        expect(shareBox!.x).toBeGreaterThan(infoBox!.x)
        expect(titleBox!.y).toBeLessThan(shareBox!.y + shareBox!.height)
        expect(shareBox!.x + shareBox!.width).toBeLessThanOrEqual(width)
        expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0)
      })
    }
  })
}

test.describe('on a phone, which has a share sheet and a finger', () => {
  test.use({ viewport: { width: 390, height: 800 }, hasTouch: true, isMobile: true })
  // Firefox has no `isMobile`, and so no coarse pointer to make a context with
  test.skip(({ browserName }) => browserName === 'firefox', 'a context of a phone needs isMobile, which Firefox does not have')

  for (const path of TOOLS) {
    test(`${path}: opens the sheet with the link, with one tap`, async ({ page, baseURL }) => {
      await stubShare(page)
      await open(page, baseURL!, path)
      await page.getByTestId('share-button').tap()
      await expect.poll(() => shared(page)).toEqual([{ title: await page.title(), url: page.url() }])
      await expect(page.getByRole('menuitem')).toHaveCount(0)
    })
  }

  test('takes a closed sheet for no failure: nothing is copied or said', async ({ page, baseURL }) => {
    await stubClipboard(page)
    await stubShare(page, true)
    await open(page, baseURL!, '/stripes?station=00011')
    await page.getByTestId('share-button').tap()
    await expect.poll(async () => (await shared(page)).length).toBe(1)
    await expect(toastText(page, en.share.linkCopied)).toHaveCount(0)
    expect(await clipboard(page)).toBe('')
  })

  test('copies the link where the browser has no share sheet', async ({ page, baseURL }) => {
    await stubClipboard(page)
    await page.addInitScript(() => Object.defineProperty(navigator, 'share', { configurable: true, value: undefined }))
    await open(page, baseURL!, '/meteogram?station=10147')
    await page.getByTestId('share-button').tap()
    await expect(toastText(page, en.share.linkCopied)).toBeVisible()
    expect(await clipboard(page)).toBe(page.url())
  })
})

// the comparison (GH-4826) has no About and no picture of its own: Share is its one control in the head, in the place of the "Copy link" button it had
const COMPARE = '/compare?side=dwd/observation/03379&side=dwd/observation/01975'

test.describe('the comparison', () => {
  test.describe('on a wide screen', () => {
    test.use({ viewport: { width: 1280, height: 900 } })

    test('has the Share control in the head, which copies the address with its sides, and no button of its own for it', async ({ page, baseURL }) => {
      await stubClipboard(page)
      await page.addInitScript(() => Object.defineProperty(navigator, 'share', { configurable: true, value: undefined }))
      await open(page, baseURL!, COMPARE)
      await expect(page.getByTestId('compare-copy-link')).toHaveCount(0)
      const share = page.getByTestId('share-button')
      await expect(share).toBeVisible()
      const [shareBox, titleBox] = [await share.boundingBox(), await page.getByRole('heading', { level: 1 }).boundingBox()]
      expect(shareBox!.x).toBeGreaterThan(titleBox!.x + titleBox!.width - 1)
      await share.click()
      await expect(toastText(page, en.share.linkCopied)).toBeVisible()
      const link = new URL(await copiedText(page))
      expect(link.pathname).toBe('/compare')
      expect(link.searchParams.getAll('side')).toEqual(['dwd/observation/03379', 'dwd/observation/01975'])
      expect(link.href).toBe(new URL(page.url()).href)
    })
  })

  test.describe('on a 320 px screen in de', () => {
    test.use({ viewport: { width: 320, height: 800 }, hasTouch: true })

    test('has the icon in the row of the title, though there is no ⓘ, and does not scroll sideways', async ({ page, baseURL }) => {
      await open(page, baseURL!, COMPARE, 'de')
      const share = page.getByTestId('share-button')
      await expect(share).toBeVisible()
      await expect(share).toHaveAccessibleName(locale('de').share.button)
      const [shareBox, titleBox] = [await share.boundingBox(), await page.getByRole('heading', { level: 1 }).boundingBox()]
      expect(shareBox!.width).toBeGreaterThanOrEqual(44)
      expect(titleBox!.y).toBeLessThan(shareBox!.y + shareBox!.height)
      expect(shareBox!.x + shareBox!.width).toBeLessThanOrEqual(320)
      expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0)
    })
  })
})
