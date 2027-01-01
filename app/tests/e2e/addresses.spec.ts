import type { Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'
import { mockBackend } from './accessibility/mock-backend'
import { gotoWaitsForHydration } from './hydration'

// The addresses of the tools: what the address bar holds is what is on the screen, so that a reload and a shared link show it (GH-4853, GH-4843, GH-4909).
// The backend is the accessibility spec's mock.

// the server's page is on the screen before the script has taken it over (GH-4668): `goto` returns when it has
gotoWaitsForHydration(test)
test.use({ viewport: { width: 1280, height: 900 } })

const en = JSON.parse(readFileSync(fileURLToPath(new URL('../../i18n/locales/en.json', import.meta.url)), 'utf-8'))

async function open(page: Page, baseURL: string, path: string) {
  await mockBackend(page, baseURL)
  await page.goto(path)
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
}

/** A query parameter of the address, or null */
const param = (page: Page, name: string) => new URL(page.url()).searchParams.get(name)

/** A step to another view of the page, as the header's search makes one: a new entry of the history */
async function push(page: Page, path: string) {
  await page.evaluate(to => (window as any).useNuxtApp?.().$router.push(to) ?? (document.querySelector('#__nuxt') as any).__vue_app__.config.globalProperties.$router.push(to), path)
}

const EXPLORER = '/explorer?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&mode=station&stations='
const HISTORY = '/history?provider=dwd&network=observation&resolution=daily&dataset=climate_summary&stations='

test.describe('the link of the tool that is open (GH-4853)', () => {
  // the last of each is what the tool adds to the address it was opened with, once it has its data: empty where it adds nothing
  const VIEWS = [
    ['/stripes', '/stripes?station=00011', 'station', '00011', 'show_title='],
    ['/meteogram', '/meteogram?station=10147', 'station', '10147', ''],
    ['/explorer', `${EXPLORER}00011`, 'stations', '00011', 'parameters='],
    ['/history', `${HISTORY}00011`, 'stations', '00011', ''],
    ['/map', '/map?station=10147', 'station', '10147', ''],
    ['/kostra', '/kostra?lat=52.5200&lon=13.4000', 'lat', '52.5200', ''],
  ] as const
  for (const [tool, view, name, value, written] of VIEWS) {
    test(`${tool}: a click on its tab leaves the view and its address`, async ({ page, baseURL }) => {
      await open(page, baseURL!, view)
      // the header's tab, or the footer's link for the tools the header has in its More menu
      const header = page.getByRole('navigation', { name: en.shell.mainNav }).locator(`a[aria-current="page"]`)
      const tab = ['/history', '/map', '/kostra'].includes(tool) ? page.locator(`footer a[href^="${tool}"]`) : header
      // the tab is the address as it is now, which the tool has written; the address the view was opened with names the station too, so what the tool
      // adds is waited for before the address is read (GH-5306)
      await expect.poll(() => page.url()).toContain(written)
      await expect.poll(() => tab.getAttribute('href')).toContain(`${name}=${value}`)
      const before = page.url()
      await tab.click()
      await page.getByRole('heading', { level: 1 }).click()
      expect(page.url()).toBe(before)
      expect(param(page, name)).toBe(value)
    })
  }

  test('a phone\'s tab bar does the same', async ({ page, baseURL }) => {
    await page.setViewportSize({ width: 390, height: 800 })
    await open(page, baseURL!, '/stripes?station=00011')
    const tab = page.locator('a.tabbar-item[aria-current="page"]')
    await expect.poll(() => tab.getAttribute('href')).toContain('station=00011')
    await tab.click()
    expect(param(page, 'station')).toBe('00011')
  })
})

test.describe('another view of the page that is open (GH-4853)', () => {
  test('the Explorer takes a new entry of the history, and Back takes the screen back with the address', async ({ page, baseURL }) => {
    await open(page, baseURL!, `${EXPLORER}00011`)
    await expect(page.getByText('Donaueschingen (Landeplatz)').first()).toBeVisible()
    await push(page, `${EXPLORER}00044`)
    await expect(page.getByText('Großenkneten').first()).toBeVisible()
    await expect.poll(() => param(page, 'stations')).toBe('00044')
    await page.goBack()
    await expect(page.getByText('Donaueschingen (Landeplatz)').first()).toBeVisible()
    await expect(page.getByText('Großenkneten')).toHaveCount(0)
    await expect.poll(() => param(page, 'stations')).toBe('00011')
  })
})

test.describe('the search of the Map (GH-4843)', () => {
  test('is in the address as it is typed, stays with a station picked, and adds no history entry', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/map')
    const entries = () => page.evaluate(() => window.history.length)
    const before = await entries()
    await page.locator('#map-search').pressSequentially('Hamburg')
    await expect.poll(() => param(page, 'q')).toBe('Hamburg')
    await page.getByRole('button', { name: /HAMBURG-FUHLSBUETTEL/ }).first().click()
    await expect.poll(() => param(page, 'station')).toBe('10147')
    expect(param(page, 'q')).toBe('Hamburg')
    expect(await entries()).toBe(before)
  })

  test('typed just before leaving the page is not written onto the next page\'s address', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/map')
    await page.locator('#map-search').pressSequentially('Hamburg')
    // History is in the header's More menu: the footer's link is the same move
    await page.locator('footer a[href="/history"]').click()
    await expect.poll(() => new URL(page.url()).pathname).toBe('/history')
    // past the pause the Map waits for before it writes
    await page.waitForTimeout(800)
    expect(new URL(page.url()).pathname).toBe('/history')
    expect(param(page, 'q')).toBeNull()
  })

  test('leaves a linked position in the address while the stations are on their way, and goes with an address that has none', async ({ page, baseURL }) => {
    await mockBackend(page, baseURL!)
    let release!: () => void
    const listed = new Promise<void>(resolve => (release = resolve))
    await page.route('**/api/stations?**', async (route) => {
      await listed
      await route.fallback()
    })
    await page.goto('/map?lat=52.5200&lon=13.4000')
    await page.locator('#map-search').pressSequentially('Hamburg')
    await expect.poll(() => param(page, 'q')).toBe('Hamburg')
    expect(param(page, 'lat')).toBe('52.5200')
    release()
    // the linked position is picked once the list is there
    await expect(page.getByRole('heading', { name: 'BERLIN-TEMPELHOF' }).first()).toBeVisible()
    // as the header's search opens a station
    await push(page, '/map?station=10865')
    await expect.poll(() => param(page, 'station')).toBe('10865')
    await expect(page.getByRole('heading', { name: 'MUENCHEN-STADT' }).first()).toBeVisible()
    expect(param(page, 'q')).toBeNull()
  })

  test('of a link stays in the address when a station is picked, and leaves it when it is cleared', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/map?q=berlin')
    await expect(page.locator('#map-search')).toHaveValue('berlin')
    await page.locator('#map-search').fill('')
    await expect.poll(() => param(page, 'q')).toBeNull()
  })
})

test.describe('the station of a link (GH-4909)', () => {
  test('stays in the History\'s address where the link names no resolution', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/history?provider=dwd&network=observation&stations=00011')
    await expect(page.getByRole('combobox').first()).toBeVisible()
    await page.waitForLoadState('networkidle')
    expect(param(page, 'stations')).toBe('00011')
  })

  test('stays in the Stripes\' address when a setting is toggled before the stations have arrived', async ({ page, baseURL }) => {
    await mockBackend(page, baseURL!)
    let release!: () => void
    const listed = new Promise<void>(resolve => (release = resolve))
    await page.route('**/api/stations?**', async (route) => {
      await listed
      await route.fallback()
    })
    await page.goto('/stripes?station=00011')
    await page.getByRole('button', { name: en.stripes.settingsTitle, exact: true }).last().click()
    await page.getByRole('checkbox', { name: en.stripes.showTitleOption }).click()
    await expect.poll(() => param(page, 'show_title')).toBe('false')
    expect(param(page, 'station')).toBe('00011')
    release()
    await expect(page.getByText('Donaueschingen (Landeplatz)').first()).toBeVisible()
    expect(param(page, 'station')).toBe('00011')
  })
})

test('a link in the documentation\'s text takes a visitor who picked German to the German tool (GH-4909)', async ({ page, baseURL }) => {
  await page.context().addCookies([{ name: 'wd_lang_pick', value: 'de', url: baseURL! }])
  await open(page, baseURL!, '/docs/web-app/explorer')
  // the page around the documentation is in the pick's language once the app has mounted
  await expect(page.locator('html')).toHaveAttribute('lang', /^de/)
  // the link is written with the language or without, by whether the page has hydrated over what the server sent
  await page.locator('main a[href*="/explorer?"]').first().click()
  await expect.poll(() => new URL(page.url()).pathname).toBe('/de/explorer')
  await expect(page.locator('html')).toHaveAttribute('lang', /^de/)
})
