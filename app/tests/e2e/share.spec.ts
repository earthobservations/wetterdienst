import type { Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'
import { mockBackend } from './accessibility/mock-backend'
import { copiedText, stubClipboard } from './clipboard'
import { gotoWaitsForHydration } from './hydration'

// The Share control of the tools (GH-4786): in the head of each tool beside About, it copies the link of the view as the address of the page holds it,
// offers the device's share sheet where there is one and, where the tool has a picture of the view, its address. The backend is the accessibility spec's mock.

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

  for (const path of ['/explorer', '/meteogram', '/stripes', '/history', '/map', '/kostra']) {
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

  test('gives the climate stripes\' link or their picture from a list, by the keyboard, and the focus comes back', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/stripes?station=00011&kind=temperature')
    // the picture's address is offered once the stripes are on the screen: with the station chosen and nothing shown yet it is not
    await page.getByTestId('share-button').focus()
    await page.keyboard.press('Enter')
    await expect(page.getByRole('menuitem')).toHaveText([en.share.copyLink])
    await page.keyboard.press('Escape')
    await page.getByRole('button', { name: 'Show', exact: true }).click()
    await expect(page.locator('.sc-canvas[data-drawn="true"] svg').first()).toBeVisible()
    const share = page.getByTestId('share-button')
    await share.focus()
    await page.keyboard.press('Enter')
    const items = page.getByRole('menuitem')
    await expect(items).toHaveText([en.share.copyLink, en.share.copyImage])
    await page.keyboard.press('ArrowDown')
    await page.keyboard.press('Enter')
    await expect(toastText(page, en.share.imageCopied)).toBeVisible()
    expect(await clipboard(page)).toBe(`${baseURL}/stripes.svg?station=00011`)
    // the list is closed and the focus is on the button that opened it
    await expect(items).toHaveCount(0)
    await expect(share).toBeFocused()
    await page.keyboard.press('Enter')
    await page.keyboard.press('Enter')
    await expect(toastText(page, en.share.linkCopied)).toBeVisible()
    expect(await clipboard(page)).toBe(page.url())
    expect(page.url()).toContain('station=00011')
  })

  test('offers the picture of the stripes only when there are stripes: not with no station chosen', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/stripes')
    const share = page.getByTestId('share-button')
    await share.focus()
    await page.keyboard.press('Enter')
    await expect(page.getByRole('menuitem')).toHaveText([en.share.copyLink])
  })

  test('offers the picture of the forecast once the forecast is loaded, and its address is the station\'s', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/meteogram?station=10147')
    const share = page.getByTestId('share-button')
    await expect(async () => {
      await share.focus()
      await page.keyboard.press('Enter')
      await expect(page.getByRole('menuitem', { name: en.share.copyImage })).toBeVisible({ timeout: 1500 })
    }).toPass({ timeout: 30_000 })
    await page.getByRole('menuitem', { name: en.share.copyImage }).click()
    expect(await clipboard(page)).toBe(`${baseURL}/meteogram.svg?station=10147`)
  })

  test('puts the share sheet of a browser that has one in the list, after the link, with the link as it is', async ({ page, baseURL }) => {
    await page.addInitScript(() => {
      (window as unknown as { shared: unknown[] }).shared = []
      Object.defineProperty(navigator, 'share', {
        configurable: true,
        value: async (data: ShareData) => {
          (window as unknown as { shared: unknown[] }).shared.push(data)
        },
      })
    })
    await open(page, baseURL!, '/history?provider=dwd&network=observation&stations=00011')
    const share = page.getByTestId('share-button')
    await expect(share).toHaveAttribute('aria-haspopup', 'menu')
    await share.click()
    await expect(page.getByRole('menuitem')).toHaveText([en.share.copyLink, en.share.shareVia])
    await page.getByRole('menuitem', { name: en.share.shareVia }).click()
    await expect.poll(() => page.evaluate(() => (window as unknown as { shared: unknown[] }).shared)).toEqual([{ title: await page.title(), url: page.url() }])
    await expect(share).toBeFocused()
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

    for (const path of ['/explorer', '/meteogram', '/stripes', '/history', '/map', '/kostra']) {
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

  test('opens the sheet with the link, with one tap, for a tool with no picture', async ({ page, baseURL }) => {
    await page.addInitScript(() => {
      (window as unknown as { shared: unknown[] }).shared = []
      Object.defineProperty(navigator, 'share', {
        configurable: true,
        value: async (data: ShareData) => {
          (window as unknown as { shared: unknown[] }).shared.push(data)
        },
      })
    })
    await open(page, baseURL!, '/explorer?provider=dwd&network=observation&stations=00011')
    const share = page.getByTestId('share-button')
    await expect(share).toBeVisible()
    await expect(share).not.toHaveAttribute('aria-haspopup', 'menu')
    await share.tap()
    await expect.poll(() => page.evaluate(() => (window as unknown as { shared: unknown[] }).shared)).toEqual([{ title: await page.title(), url: page.url() }])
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
