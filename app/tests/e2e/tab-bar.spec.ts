import type { Locator, Page } from '@playwright/test'
import type { LocaleCode } from '../../shared/utils/locales'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test } from '@playwright/test'
import { localeOf } from '../../shared/utils/locales'
import { mockBackend } from './accessibility/mock-backend'
import { gotoWaitsForHydration } from './hydration'
import { expectAtLeastPx } from './target-size'

// The choice of the four tools in the phone's tab bar (GH-3846) and the Menu's mark on the pages of its sheet
// (GH-3851), in a browser: the list with its line and the preview of the bar, drag by the handle with the mouse (and,
// in Chromium, by touch), the arrow buttons that do what dragging does (WCAG 2.5.7, 2.1.1) with their status and
// their focus, that the choice is kept across a reload, that a storage that fails or holds nonsense leaves the app
// working with the default, and that the Menu is marked on every page that is in its sheet. At 390 and 320 px, light
// and dark. The backend is the accessibility spec's mock, so nothing here reaches a provider.

// the server's page is on the screen before the script has taken it over (GH-4668): `goto` returns when it has
gotoWaitsForHydration(test)

const LOCALES = ['cs', 'da', 'de-hh', 'de', 'en', 'es', 'fr', 'it', 'lb', 'nl', 'pl']
const messages = Object.fromEntries(LOCALES.map(code => [code, JSON.parse(readFileSync(fileURLToPath(new URL(`../../i18n/locales/${code}.json`, import.meta.url)), 'utf-8'))]))
const en = messages.en

const DEFAULT_ORDER = ['forecast', 'explorer', 'stripes', 'radar', 'climate', 'compare', 'history', 'map', 'kostra', 'query']
const WITH_MAP = ['history', 'forecast', 'explorer', 'stripes', 'radar', 'climate', 'compare', 'map', 'kostra', 'query']
const NAMES: Record<string, string> = { forecast: en.nav.meteogram, explorer: en.nav.explorer, stripes: en.nav.stripes, radar: en.nav.radar, climate: en.nav.climate, history: en.nav.history, compare: en.compare.navLabel, map: en.nav.map, kostra: en.nav.kostra, query: en.nav.query }

type Mode = 'light' | 'dark'

interface Options {
  language?: string
  mode?: Mode
  /** What `wd_settings` holds before the page starts, when it is not the default */
  settings?: unknown
  /** A localStorage that throws, as a browser does with its storage blocked */
  blockedStorage?: boolean
}

async function open(page: Page, baseURL: string, path: string, options: Options = {}) {
  const { language = 'en', mode = 'light', settings, blockedStorage } = options
  await page.context().addCookies([{ name: 'wd_lang_pick', value: language, url: baseURL }])
  await page.addInitScript(({ mode, settings, blockedStorage }) => {
    if (blockedStorage) {
      const refuse = () => {
        throw new DOMException('The operation is insecure.', 'SecurityError')
      }
      Object.defineProperty(window, 'localStorage', { configurable: true, get: refuse })
      return
    }
    // an init script runs on every load: the first one writes the state, a reload keeps what the page has stored since
    if (!sessionStorage.getItem('e2e-seeded')) {
      sessionStorage.setItem('e2e-seeded', '1')
      localStorage.setItem('nuxt-color-mode', mode)
      if (settings !== undefined)
        localStorage.setItem('wd_settings', typeof settings === 'string' ? settings : JSON.stringify(settings))
    }
  }, { mode, settings, blockedStorage })
  await mockBackend(page, baseURL)
  await page.goto(path)
  await expect(page.locator('html')).toHaveAttribute('lang', localeOf(language as LocaleCode).tag)
  // the first page of a dev server's run is compiled on request
  await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible({ timeout: 20_000 })
}

/** A settings blob of the current version with the order of the bar given */
function settingsWith(tabBar: unknown) {
  return {
    version: 2,
    friendlyLabels: true,
    convertUnits: true,
    units: {},
    stripes: { showTitle: true, showYears: true, showSource: true, showDataAvailability: true },
    tabBar,
  }
}

const bar = (page: Page) => page.locator('.app-tabbar')
const barTexts = (page: Page) => bar(page).locator('li').allInnerTexts()
const menuTab = (page: Page) => bar(page).getByRole('button', { name: en.header.menu, exact: true })
/**
 * Presses the Menu's tab. The bars slide away when the page is scrolled down (GH-4226), and a move in the chooser scrolls it
 * to the button: a turn of the wheel upwards brings them back, as it does a reader's.
 */
async function pressMenuTab(page: Page) {
  await page.mouse.move(200, 400)
  await page.mouse.wheel(0, -60)
  await expect(menuTab(page)).toBeInViewport()
  await menuTab(page).click()
}
/** A link of the Menu's sheet by the name of its page: a tool's name carries where it is, in visually hidden text (GH-3934) */
function sheetLink(page: Page, name: string) {
  return page.getByRole('dialog', { name: en.header.menu })
    .getByRole('link', { name: new RegExp(`^${name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}( ?, (${en.shell.toolInBar}|${en.shell.toolMenuOnly}))?$`) })
}
const chooser = (page: Page) => page.getByTestId('bar-chooser')
const row = (page: Page, tool: string) => chooser(page).locator(`li[data-row][data-tool="${tool}"]`)
const handle = (page: Page, tool: string) => row(page, tool).getByTestId('bar-handle')
const move = (page: Page, tool: string, dir: 'up' | 'down') => row(page, tool).locator(`button[data-dir="${dir}"]`)
const previewTexts = (page: Page) => chooser(page).getByTestId('bar-preview').locator('[data-preview-tool]').allInnerTexts()
const status = (page: Page) => chooser(page).getByTestId('bar-status')
const stored = (page: Page) => page.evaluate(() => JSON.parse(localStorage.getItem('wd_settings') ?? 'null')?.tabBar ?? null)
const names = (order: string[]) => order.map(tool => NAMES[tool]!)

/** Scrolls the list to where all of it is clear of the header, the sticky preview and the tab bar */
async function showList(page: Page) {
  await chooser(page).getByTestId('bar-group-bar').scrollIntoViewIfNeeded()
  await page.evaluate(() => {
    const top = document.querySelector('[data-testid="bar-group-bar"]')!.getBoundingClientRect().top
    window.scrollBy(0, top - 200)
  })
  await page.waitForTimeout(100)
}

/** The middle of an element, in the window */
async function middle(locator: Locator) {
  const box = (await locator.boundingBox())!
  return { x: box.x + box.width / 2, y: box.y + box.height / 2 }
}

/** Presses on the handle of `tool`, moves to the middle of `target`'s row and, with `drop`, lets go */
async function drag(page: Page, tool: string, target: string, { drop = true, below = 0 }: { drop?: boolean, below?: number } = {}) {
  const from = await middle(handle(page, tool))
  const to = await middle(row(page, target))
  await page.mouse.move(from.x, from.y)
  await page.mouse.down()
  await page.mouse.move(to.x, to.y + below, { steps: 12 })
  if (drop)
    await page.mouse.up()
}

/**
 * Walks the focus over the buttons of the list and the Reset button by Tab, and back by Shift+Tab: in the order of the
 * list, each one in the window and with nothing standing over it (sampled at the middle and the corners), which is what
 * the preview that stays under the header would be, for a button that was scrolled to from below
 */
async function walkFocus(page: Page) {
  const look = () => page.evaluate(() => {
    const el = document.activeElement as HTMLElement
    const box = el.getBoundingClientRect()
    const points = [[0.5, 0.5], [0.1, 0.1], [0.9, 0.1], [0.1, 0.9], [0.9, 0.9]].map(([x, y]) => document.elementFromPoint(box.left + box.width * x!, box.top + box.height * y!))
    return {
      label: el.getAttribute('aria-label') ?? el.textContent!.trim(),
      visible: box.top >= -0.5 && box.bottom <= window.innerHeight + 0.5,
      obscured: points.filter(point => point !== el && !el.contains(point)).length,
    }
  })
  const walk = async (key: 'Tab' | 'Shift+Tab', stops: number) => {
    const labels: string[] = []
    for (let stop = 0; stop < stops; stop++) {
      const state = await look()
      labels.push(state.label)
      expect(state.visible, state.label).toBe(true)
      expect(state.obscured, `${state.label} is covered (${key})`).toBe(0)
      if (stop < stops - 1)
        await page.keyboard.press(key)
    }
    return labels
  }
  const forward = [...DEFAULT_ORDER.flatMap(tool => [`Move ${NAMES[tool]} up`, `Move ${NAMES[tool]} down`]), en.settings.bar.reset]
  await move(page, 'forecast', 'up').focus()
  expect(await walk('Tab', forward.length)).toEqual(forward)
  // one stop past the list, and back: Reset is then scrolled to from below, which is where the preview would cover it
  await page.keyboard.press('Tab')
  await page.keyboard.press('Shift+Tab')
  expect(await walk('Shift+Tab', forward.length)).toEqual([...forward].reverse())
}

const SIZES = [
  { width: 390, height: 844 },
  { width: 320, height: 640 },
]

for (const size of SIZES) {
  for (const mode of ['light', 'dark'] as const) {
    test.describe(`the chooser at ${size.width} px, ${mode}`, () => {
      test.use({ viewport: size })

      test('lists the tools above and below the line, with a preview of the bar, and no sideways scroll', async ({ page, baseURL }) => {
        await open(page, baseURL!, '/settings', { mode })
        await expect(page.locator('html')).toHaveClass(mode === 'dark' ? /dark/ : /^((?!dark).)*$/)
        await expect(chooser(page).locator('h3')).toHaveText([en.settings.bar.inBar, en.settings.bar.inMenu])
        await expect(chooser(page).getByTestId('bar-group-bar').locator('li')).toHaveCount(4)
        await expect(chooser(page).getByTestId('bar-group-menu').locator('li')).toHaveCount(6)
        expect(await previewTexts(page)).toEqual(names(DEFAULT_ORDER.slice(0, 4)))
        await expect(chooser(page).getByTestId('bar-preview')).toHaveAttribute('aria-label', `Preview of the bar: ${names(DEFAULT_ORDER.slice(0, 4)).join(', ')}, Menu`)
        // the line is drawn between the two lists
        const line = await chooser(page).getByTestId('bar-group-menu').evaluate(node => getComputedStyle(node).borderTopStyle)
        expect(line).toBe('dashed')
        expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(0)
        // no part of the card reaches past the window
        const overflow = await chooser(page).evaluate((node) => {
          const width = document.documentElement.clientWidth
          return [...node.querySelectorAll('*')].filter(el => el.getBoundingClientRect().right > width + 1).map(el => el.className)
        })
        expect(overflow).toEqual([])
      })

      test('has a handle and two buttons on every row that are larger than 24 px (2.5.8), with a name for each button', async ({ page, baseURL }) => {
        await open(page, baseURL!, '/settings', { mode })
        const targets = await chooser(page).evaluate(node => [...node.querySelectorAll('[data-testid="bar-handle"], button.bar-move')].map((el) => {
          const box = el.getBoundingClientRect()
          return { kind: el.getAttribute('data-testid') ?? 'button', width: box.width, height: box.height, label: el.getAttribute('aria-label') }
        }))
        expect(targets).toHaveLength(30)
        for (const target of targets) {
          expectAtLeastPx(target.width, 24, JSON.stringify(target))
          expectAtLeastPx(target.height, 24, JSON.stringify(target))
        }
        // the app's own measure is 40 px, which is room for a thumb
        for (const target of targets.filter(item => item.kind === 'button')) {
          expect(target.width).toBeGreaterThanOrEqual(39.5)
          expect(target.height).toBeGreaterThanOrEqual(39.5)
          expect(target.label).toMatch(/^Move .+ (up|down)$/)
        }
        // the handle is for the pointer only: no stop, nothing read out
        await expect(chooser(page).getByTestId('bar-handle').first()).toHaveAttribute('aria-hidden', 'true')
      })

      test('moves a tool by dragging its handle: the preview follows the pointer, the move is made on the drop and kept after a reload', async ({ page, baseURL }) => {
        await open(page, baseURL!, '/settings', { mode })
        await showList(page)
        await drag(page, 'climate', 'explorer', { drop: false })
        // while the pointer is down: the list stays, the row it lands on is marked, the preview is the bar after the drop
        expect(await previewTexts(page)).toEqual(names(['forecast', 'climate', 'explorer', 'stripes']))
        await expect(row(page, 'climate')).toHaveAttribute('data-dragging', '')
        await expect(row(page, 'explorer')).toHaveAttribute('data-drop', 'before')
        await expect(chooser(page).getByTestId('bar-preview-menu')).toHaveText(`Only in the Menu: ${en.nav.radar}, ${en.compare.navLabel}, ${en.nav.history}, ${en.nav.map}, ${en.nav.kostra}, ${en.nav.query}`)
        // the preview is in view while the list is dragged
        await expect(chooser(page).getByTestId('bar-preview')).toBeInViewport({ ratio: 1 })
        expect(await barTexts(page)).toEqual([...names(DEFAULT_ORDER.slice(0, 4)), en.header.menu])
        await page.mouse.up()
        await expect(status(page)).toHaveText(`${en.nav.climate} is now in the bar, at place 2 of 4. ${en.nav.radar} is now only in the Menu.`)
        expect(await stored(page)).toEqual(['forecast', 'climate', 'explorer', 'stripes', 'radar', 'compare', 'history', 'map', 'kostra', 'query'])
        // the bar at the foot of the window is the one the preview showed
        expect(await barTexts(page)).toEqual([...names(['forecast', 'climate', 'explorer', 'stripes']), en.header.menu])
        await expect(row(page, 'radar')).toBeVisible()
        await expect(chooser(page).getByTestId('bar-group-menu').locator('li')).toHaveCount(6)
        // kept across a load
        await page.reload()
        await expect(chooser(page)).toBeVisible()
        expect(await barTexts(page)).toEqual([...names(['forecast', 'climate', 'explorer', 'stripes']), en.header.menu])
        expect(await previewTexts(page)).toEqual(names(['forecast', 'climate', 'explorer', 'stripes']))
        expect(await stored(page)).toEqual(['forecast', 'climate', 'explorer', 'stripes', 'radar', 'compare', 'history', 'map', 'kostra', 'query'])
      })

      test('moves a tool out of the bar by dragging it below the line, and cancels a drag on Escape', async ({ page, baseURL }) => {
        await open(page, baseURL!, '/settings', { mode })
        await showList(page)
        await drag(page, 'forecast', 'climate', { drop: false, below: 10 })
        expect(await previewTexts(page)).toEqual(names(['explorer', 'stripes', 'radar', 'climate']))
        await expect(row(page, 'climate')).toHaveAttribute('data-drop', 'after')
        await page.keyboard.press('Escape')
        await page.mouse.up()
        await expect(chooser(page).locator('[data-dragging]')).toHaveCount(0)
        expect(await previewTexts(page)).toEqual(names(DEFAULT_ORDER.slice(0, 4)))
        expect(await stored(page)).toEqual(DEFAULT_ORDER)
        // the same drag, let go
        await drag(page, 'forecast', 'climate', { below: 10 })
        expect(await stored(page)).toEqual(['explorer', 'stripes', 'radar', 'climate', 'forecast', 'compare', 'history', 'map', 'kostra', 'query'])
        expect(await barTexts(page)).toEqual([...names(['explorer', 'stripes', 'radar', 'climate']), en.header.menu])
        await expect(status(page)).toHaveText(`${en.nav.meteogram} is now only in the Menu. ${en.nav.climate} is now in the bar, at place 4 of 4.`)
      })

      test('does everything dragging does by the arrow buttons, with the keyboard, and says what moved', async ({ page, baseURL }) => {
        await open(page, baseURL!, '/settings', { mode })
        await move(page, 'climate', 'up').focus()
        await page.keyboard.press('Enter')
        await expect(status(page)).toHaveText(`${en.nav.climate} is now in the bar, at place 4 of 4. ${en.nav.radar} is now only in the Menu.`)
        // the focus is on the same button, in the row where the tool now is
        await expect(move(page, 'climate', 'up')).toBeFocused()
        expect(await barTexts(page)).toEqual([...names(['forecast', 'explorer', 'stripes', 'climate']), en.header.menu])
        await page.keyboard.press('Space')
        await expect(status(page)).toHaveText(`${en.nav.climate} moved to place 3 of 4 in the bar.`)
        await expect(move(page, 'climate', 'up')).toBeFocused()
        await page.keyboard.press('Enter')
        await page.keyboard.press('Enter')
        await expect(move(page, 'climate', 'up')).toBeFocused()
        expect(await stored(page)).toEqual(['climate', 'forecast', 'explorer', 'stripes', 'radar', 'compare', 'history', 'map', 'kostra', 'query'])
        // at the top of the list the button stays where it is and does nothing
        await expect(move(page, 'climate', 'up')).toHaveAttribute('aria-disabled', 'true')
        await page.keyboard.press('Enter')
        expect(await stored(page)).toEqual(['climate', 'forecast', 'explorer', 'stripes', 'radar', 'compare', 'history', 'map', 'kostra', 'query'])
        // and back out of the bar, by "down", across the line
        await move(page, 'climate', 'down').focus()
        for (let press = 0; press < 4; press++)
          await page.keyboard.press('Enter')
        await expect(status(page)).toHaveText(`${en.nav.climate} is now only in the Menu. ${en.nav.radar} is now in the bar, at place 4 of 4.`)
        await expect(move(page, 'climate', 'down')).toBeFocused()
        expect(await stored(page)).toEqual(['forecast', 'explorer', 'stripes', 'radar', 'climate', 'compare', 'history', 'map', 'kostra', 'query'])
        expect(await barTexts(page)).toEqual([...names(DEFAULT_ORDER.slice(0, 4)), en.header.menu])
      })

      test('reaches each button and Reset by Tab in the order of the list, and by Shift+Tab back, and none is hidden under the preview or the bars when it is focused', async ({ page, baseURL }) => {
        await open(page, baseURL!, '/settings', { mode })
        await walkFocus(page)
      })

      test('puts the default back by "Reset the bar", and says so', async ({ page, baseURL }) => {
        await open(page, baseURL!, '/settings', { mode, settings: settingsWith(WITH_MAP) })
        expect(await barTexts(page)).toEqual([...names(WITH_MAP.slice(0, 4)), en.header.menu])
        await chooser(page).getByTestId('bar-reset').click()
        await expect(status(page)).toHaveText(`The bar is back to its default: ${names(DEFAULT_ORDER.slice(0, 4)).join(', ')}.`)
        expect(await barTexts(page)).toEqual([...names(DEFAULT_ORDER.slice(0, 4)), en.header.menu])
        expect(await stored(page)).toEqual(DEFAULT_ORDER)
      })
    })
  }
}

test.describe('every language, at 320 px', () => {
  test.use({ viewport: { width: 320, height: 640 } })

  for (const code of LOCALES) {
    test(`${code}: the chooser, its status and the preview fit, and the strings are all there`, async ({ page, baseURL }) => {
      await open(page, baseURL!, '/settings', { language: code })
      const bar = messages[code].settings.bar
      expect(Object.keys(bar).sort()).toEqual(Object.keys(en.settings.bar).sort())
      await expect(chooser(page).locator('h3')).toHaveText([bar.inBar, bar.inMenu])
      // nothing of the chooser reaches past the window (the page's own units and Reset button are not the chooser's: the
      // Spanish "Restablecer valores predeterminados" makes the page wider than 320 px, which this test is not about)
      const beyond = await chooser(page).evaluate((node) => {
        const width = document.documentElement.clientWidth
        return [...node.querySelectorAll('*')].filter(el => el.getBoundingClientRect().right > width + 1).map(el => el.className)
      })
      expect(beyond).toEqual([])
      // a long name takes two lines in its row and stays inside it
      const out = await chooser(page).evaluate(node => [...node.querySelectorAll('li[data-row]')].filter((li) => {
        const box = li.getBoundingClientRect()
        return [...li.querySelectorAll('*')].some(el => el.getBoundingClientRect().right > box.right + 1)
      }).length)
      expect(out).toBe(0)
      // the first move is said in the language of the page
      await move(page, 'history', 'up').click()
      await expect(status(page)).not.toHaveText('')
      await expect(status(page)).not.toContainText('settings.bar')
      await expect(status(page)).toContainText(messages[code].nav.history)
    })
  }
})

test.describe('by touch (Chromium)', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true })

  // Playwright can send a finger's events (CDP) only to Chromium; the suite's Firefox project skips this, and
  // E2E_BROWSER=chrome runs it
  test.skip(({ browserName }) => browserName !== 'chromium', 'a finger can be sent only to Chromium')

  test('drags by the handle, which does not scroll the page, and a finger on the rest of a row does scroll it', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/settings')
    await showList(page)
    const client = await page.context().newCDPSession(page)
    const send = (type: 'touchStart' | 'touchMove' | 'touchEnd', point?: { x: number, y: number }) =>
      client.send('Input.dispatchTouchEvent', { type, touchPoints: point ? [{ x: point.x, y: point.y, id: 1 }] : [] })
    const scrollBefore = await page.evaluate(() => window.scrollY)

    // the handle: up from Compare's row to the Explorer's
    const from = await middle(handle(page, 'compare'))
    const to = await middle(row(page, 'explorer'))
    await send('touchStart', from)
    for (let step = 1; step <= 10; step++)
      await send('touchMove', { x: from.x, y: from.y + (to.y - from.y) * step / 10 })
    expect(await previewTexts(page)).toEqual(names(['forecast', 'compare', 'explorer', 'stripes']))
    expect(await page.evaluate(() => window.scrollY)).toBe(scrollBefore)
    await send('touchEnd')
    expect(await stored(page)).toEqual(['forecast', 'compare', 'explorer', 'stripes', 'radar', 'climate', 'history', 'map', 'kostra', 'query'])
    await expect(status(page)).toContainText(`${en.compare.navLabel} is now in the bar, at place 2 of 4`)

    // the name of a tool, off the handle: the finger scrolls, the order stays
    const name = await middle(row(page, 'stripes').locator('span.font-semibold'))
    await send('touchStart', name)
    for (let step = 1; step <= 10; step++)
      await send('touchMove', { x: name.x, y: name.y - 12 * step })
    await send('touchEnd')
    await page.waitForTimeout(300)
    expect(await page.evaluate(() => window.scrollY)).toBeGreaterThan(scrollBefore)
    expect(await stored(page)).toEqual(['forecast', 'compare', 'explorer', 'stripes', 'radar', 'climate', 'history', 'map', 'kostra', 'query'])
    await client.detach()
  })
})

test.describe('the Menu, on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 } })

  test('has a link to the chooser that opens the settings at it, with the focus on its heading, and the Menu marked', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/')
    await pressMenuTab(page)
    const sheet = page.getByRole('dialog', { name: en.header.menu })
    await sheet.getByRole('link', { name: en.settings.bar.title }).click()
    await expect(page).toHaveURL(/\/settings#bar$/)
    await expect(sheet).toBeHidden()
    await expect(page.getByRole('heading', { level: 2, name: en.settings.bar.title })).toBeFocused()
    await expect(menuTab(page)).toHaveAttribute('aria-current', 'true')
    await expect(chooser(page)).toBeInViewport()
  })

  test('scrolls to the chooser, with the focus on its heading, where the address `/settings#bar` is opened afresh', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/settings#bar')
    await expect(page.getByRole('heading', { level: 2, name: en.settings.bar.title })).toBeFocused()
    await expect(page.getByRole('heading', { level: 2, name: en.settings.bar.title })).toBeInViewport()
    // clear of the header that stands over the top of the page
    const heading = (await page.getByRole('heading', { level: 2, name: en.settings.bar.title }).boundingBox())!
    const header = (await page.getByRole('banner').boundingBox())!
    expect(heading.y).toBeGreaterThanOrEqual(header.y + header.height - 0.5)
  })

  test('is reached from the settings page as well: the chooser is a card of it', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/settings')
    await expect(page.getByRole('heading', { level: 2, name: en.settings.bar.title })).toBeVisible()
    await expect(menuTab(page)).toHaveAttribute('aria-current', 'true')
  })

  // the pages the sheet reaches, the ones it does not, and the tools the bar holds
  const ROUTES: Array<[string, string | null | undefined]> = [
    ['/', undefined],
    ['/impressum', undefined],
    ['/datenschutz', undefined],
    ['/meteogram', 'forecast'],
    ['/explorer', 'explorer'],
    ['/stripes', 'stripes'],
    ['/radar', 'radar'],
    ['/history', null],
    ['/providers', null],
    ['/glossary', null],
    ['/measurement', null],
    ['/methods', null],
    ['/api', null],
    ['/about', null],
    ['/support', null],
    ['/settings', null],
  ]

  for (const [route, tab] of ROUTES) {
    test(`marks ${tab === null ? 'the Menu' : tab ? `the ${tab} tab` : 'nothing'} on ${route}`, async ({ page, baseURL }) => {
      await open(page, baseURL!, route)
      await expect(bar(page).locator('[aria-current]')).toHaveCount(tab === undefined ? 0 : 1)
      if (tab === null)
        await expect(menuTab(page)).toHaveAttribute('aria-current', 'true')
      else if (tab)
        await expect(bar(page).getByRole('link', { name: NAMES[tab]!, exact: true })).toHaveAttribute('aria-current', 'page')
    })
  }

  test('follows the route through the sheet, a tab and Back, with no page load', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/')
    await expect(bar(page).locator('[aria-current]')).toHaveCount(0)
    const goBySheet = async (name: string, url: RegExp) => {
      await pressMenuTab(page)
      await sheetLink(page, name).click()
      await expect(page).toHaveURL(url)
    }
    await goBySheet(en.nav.glossary, /\/glossary$/)
    await expect(menuTab(page)).toHaveAttribute('aria-current', 'true')
    await goBySheet(en.nav.history, /\/history$/)
    await expect(menuTab(page)).toHaveAttribute('aria-current', 'true')
    await bar(page).getByRole('link', { name: en.nav.radar, exact: true }).click()
    await expect(page).toHaveURL(/\/radar/)
    await expect(menuTab(page)).not.toHaveAttribute('aria-current', 'true')
    await expect(bar(page).getByRole('link', { name: en.nav.radar, exact: true })).toHaveAttribute('aria-current', 'page')
    await goBySheet(en.footer.about, /\/about$/)
    await expect(menuTab(page)).toHaveAttribute('aria-current', 'true')
    await goBySheet(en.nav.home, /\/$/)
    await expect(bar(page).locator('[aria-current]')).toHaveCount(0)
    await page.goBack()
    await expect(page).toHaveURL(/\/about$/)
    await expect(menuTab(page)).toHaveAttribute('aria-current', 'true')
    await page.goBack()
    await expect(page).toHaveURL(/\/radar/)
    await expect(menuTab(page)).not.toHaveAttribute('aria-current', 'true')
    await expect(bar(page).locator('[aria-current="page"]')).toHaveCount(1)
  })

  test('marks the tab of a tool the reader moved into the bar, and the Menu on the one it left out', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/history', { settings: settingsWith(WITH_MAP) })
    expect(await barTexts(page)).toEqual([...names(WITH_MAP.slice(0, 4)), en.header.menu])
    await expect(bar(page).getByRole('link', { name: en.nav.history, exact: true })).toHaveAttribute('aria-current', 'page')
    await expect(menuTab(page)).not.toHaveAttribute('aria-current')
    await expect(bar(page).getByRole('link', { name: en.nav.radar })).toHaveCount(0)
    // Radar is in the sheet now, and its page is the Menu's
    await pressMenuTab(page)
    await sheetLink(page, en.nav.radar).click()
    await expect(page).toHaveURL(/\/radar/)
    await expect(menuTab(page)).toHaveAttribute('aria-current', 'true')
    await expect(bar(page).locator('[aria-current="page"]')).toHaveCount(0)
  })

  test('follows a choice made on the settings page at once, on the page itself', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/settings')
    await expect(menuTab(page)).toHaveAttribute('aria-current', 'true')
    await move(page, 'climate', 'up').click()
    // Radar left the bar for the Menu: its tab is gone, and the pages of the sheet go on marking the Menu
    expect(await barTexts(page)).toEqual([...names(['forecast', 'explorer', 'stripes', 'climate']), en.header.menu])
    await pressMenuTab(page)
    await sheetLink(page, en.nav.radar).click()
    await expect(page).toHaveURL(/\/radar/)
    await expect(menuTab(page)).toHaveAttribute('aria-current', 'true')
    // the choice stays after the navigation, and a page of a tool in the bar marks its tab
    await bar(page).getByRole('link', { name: en.nav.climate, exact: true }).click()
    await expect(page).toHaveURL(/\/climate$/)
    await expect(bar(page).getByRole('link', { name: en.nav.climate, exact: true })).toHaveAttribute('aria-current', 'page')
    await expect(menuTab(page)).not.toHaveAttribute('aria-current')
  })
})

test.describe('a storage that is wrong, blocked or full of nonsense', () => {
  test.use({ viewport: { width: 390, height: 844 } })

  const WRONG: Array<[string, unknown, string[]]> = [
    ['a tool that does not exist', settingsWith(['satellite', 'history', 'forecast', 'explorer', 'stripes']), ['history', 'forecast', 'explorer', 'stripes']],
    ['too few tools', settingsWith(['radar']), ['radar', 'forecast', 'explorer', 'stripes']],
    ['too many', settingsWith([...WITH_MAP, 'map', 'weather']), WITH_MAP.slice(0, 4)],
    ['a tool twice', settingsWith(['history', 'history', 'history', 'history']), ['history', 'forecast', 'explorer', 'stripes']],
    ['no list', settingsWith('history'), DEFAULT_ORDER.slice(0, 4)],
    ['a list of numbers', settingsWith([1, 2, 3, 4]), DEFAULT_ORDER.slice(0, 4)],
    ['an empty list', settingsWith([]), DEFAULT_ORDER.slice(0, 4)],
    ['a null', settingsWith(null), DEFAULT_ORDER.slice(0, 4)],
    ['settings of an earlier version, with no choice', { version: 1, friendlyLabels: false, convertUnits: true }, DEFAULT_ORDER.slice(0, 4)],
    ['text that is no JSON', '{not json', DEFAULT_ORDER.slice(0, 4)],
    ['a string for the whole of it', '"forecast"', DEFAULT_ORDER.slice(0, 4)],
  ]

  for (const [name, settings, bar4] of WRONG) {
    test(`shows a valid bar of four tools for ${name}, with no error`, async ({ page, baseURL }) => {
      const errors: string[] = []
      page.on('pageerror', error => errors.push(error.message))
      await open(page, baseURL!, '/settings', { settings })
      expect(await barTexts(page)).toEqual([...names(bar4), en.header.menu])
      expect(await previewTexts(page)).toEqual(names(bar4))
      await expect(chooser(page).locator('li[data-row]')).toHaveCount(10)
      // and the first move starts from it
      await move(page, bar4[1]!, 'up').click()
      expect(await barTexts(page)).toHaveLength(5)
      expect(errors).toEqual([])
    })
  }

  test('works with the browser\'s storage blocked: the default bar, the chooser in use for the visit, no error', async ({ page, baseURL }) => {
    const errors: string[] = []
    page.on('pageerror', error => errors.push(error.message))
    await open(page, baseURL!, '/settings', { blockedStorage: true })
    expect(await barTexts(page)).toEqual([...names(DEFAULT_ORDER.slice(0, 4)), en.header.menu])
    expect(await previewTexts(page)).toEqual(names(DEFAULT_ORDER.slice(0, 4)))
    // the choice holds for as long as the page does, and no longer
    await move(page, 'climate', 'up').click()
    expect(await barTexts(page)).toEqual([...names(['forecast', 'explorer', 'stripes', 'climate']), en.header.menu])
    await drag(page, 'radar', 'forecast')
    expect(await barTexts(page)).toEqual([...names(['radar', 'forecast', 'explorer', 'stripes']), en.header.menu])
    // the pages of the sheet are still marked, and a page of the app still opens (the drag has scrolled the page down: the bars
    // have slid away, GH-4226, and come back with a turn of the wheel upwards)
    await pressMenuTab(page)
    await sheetLink(page, en.nav.glossary).click()
    await expect(page).toHaveURL(/\/glossary$/)
    await expect(menuTab(page)).toHaveAttribute('aria-current', 'true')
    expect(await barTexts(page)).toEqual([...names(['radar', 'forecast', 'explorer', 'stripes']), en.header.menu])
    expect(errors).toEqual([])
  })
})

test.describe('every page, with the browser\'s storage blocked', () => {
  test.use({ viewport: { width: 390, height: 844 } })

  // measured on main with localStorage throwing: `/` and `/meteogram` opened, the pages that read the settings did not
  for (const route of ['/', '/meteogram', '/explorer', '/stripes', '/radar', '/history', '/glossary', '/measurement', '/methods', '/providers', '/api', '/about', '/support', '/settings']) {
    test(`opens ${route}, with the bar and no error`, async ({ page, baseURL }) => {
      const errors: string[] = []
      page.on('pageerror', error => errors.push(error.message))
      await open(page, baseURL!, route, { blockedStorage: true })
      await expect(bar(page)).toBeVisible()
      expect(await barTexts(page)).toEqual([...names(DEFAULT_ORDER.slice(0, 4)), en.header.menu])
      expect(errors).toEqual([])
    })
  }
})

test.describe('the wide header', () => {
  test.use({ viewport: { width: 1280, height: 800 } })
  const headerNav = (page: Page) => page.getByRole('banner').getByRole('navigation', { name: en.shell.mainNav })
  /**
   * The tools of the header in its order: the tabs of the row, and the ones that did not fit, which are in its More menu (GH-4500), opened and closed
   * again. Every tool is one of them.
   */
  const headerTools = async (page: Page) => {
    const names = await headerNav(page).locator('ul > li > a.nav-tab').allInnerTexts()
    const more = headerNav(page).getByTestId('nav-more-button')
    if (await more.count()) {
      await more.click()
      // the menu's other entry, "My places", is no tool
      names.push(...await headerNav(page).getByTestId('nav-more-panel').locator('a:not([href$="/places"]) span.font-semibold').allInnerTexts())
      await page.keyboard.press('Escape')
    }
    return names.map(name => name.trim())
  }

  test('shows all ten tools whatever the bar holds, in the order of the choice, and the chooser is still on the settings page', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/settings', { settings: settingsWith(WITH_MAP) })
    await expect.poll(() => headerTools(page)).toEqual(WITH_MAP.map(key => NAMES[key]!))
    await expect(bar(page)).toBeHidden()
    await expect(chooser(page)).toBeVisible()
  })

  test('has a chooser of one ordered list, with no preview of a bar, no Menu, no groups and no line (GH-3936)', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/settings')
    await expect(chooser(page).locator('li[data-row]')).toHaveCount(10)
    expect(await chooser(page).locator('li[data-row]').evaluateAll(rows => rows.map(row => (row as HTMLElement).dataset.tool))).toEqual(DEFAULT_ORDER)
    await expect(chooser(page).getByTestId('bar-preview')).toHaveCount(0)
    await expect(chooser(page).getByTestId('bar-preview-menu')).toHaveCount(0)
    await expect(chooser(page).getByTestId('bar-group-menu')).toHaveCount(0)
    await expect(chooser(page).locator('h3')).toHaveCount(0)
    await expect(chooser(page).getByText(en.settings.bar.inMenu)).toHaveCount(0)
    await expect(chooser(page).getByText(en.settings.bar.hintHeader)).toBeVisible()
    await expect(chooser(page).getByRole('list', { name: en.settings.bar.listHeader })).toBeVisible()
  })

  test('moves the tabs of the header when a tool is moved in the chooser, kept after a reload, and the other places keep their order', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/settings')
    await expect.poll(() => headerTools(page)).toEqual(DEFAULT_ORDER.map(key => NAMES[key]!))
    // there is no line to cross, so four steps take the climate of a place to the first place
    for (let step = 0; step < 4; step++)
      await move(page, 'climate', 'up').click()
    const expected = ['climate', 'forecast', 'explorer', 'stripes', 'radar', 'compare', 'history', 'map', 'kostra', 'query']
    await expect(status(page)).toHaveText(`${en.nav.climate} moved to place 1 of 10 in the header.`)
    await expect.poll(() => headerTools(page)).toEqual(expected.map(key => NAMES[key]!))
    expect(await stored(page)).toEqual(expected)
    await page.reload()
    await expect.poll(() => headerTools(page)).toEqual(expected.map(key => NAMES[key]!))
    // the start page's tiles keep the fixed order of the tools
    await page.goto('/')
    await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible()
    await expect.poll(() => headerTools(page)).toEqual(expected.map(key => NAMES[key]!))
    expect(await page.locator('.home-tasks li a').evaluateAll(links => links.map(link => link.getAttribute('href')))).toEqual(['/meteogram', '/explorer', '/stripes', '/radar', '/climate', '/compare', '/history', '/map', '/kostra', '/query'])
  })
})

test.describe('the Menu\'s sheet follows the chosen order (GH-3934)', () => {
  test.use({ viewport: { width: 390, height: 844 } })
  const sheet = (page: Page) => page.getByRole('dialog', { name: en.header.menu })
  const sheetTools = (page: Page) => sheet(page).locator('li[data-tool]')
  const sheetOrder = (page: Page) => sheetTools(page).evaluateAll(items => items.map(item => (item as HTMLElement).dataset.tool))

  for (const mode of ['light', 'dark'] as const) {
    test(`lists the tools in the order set in the settings, the bar's four first with a line and the rest with a lighter one, ${mode}`, async ({ page, baseURL }) => {
      await open(page, baseURL!, '/settings', { mode })
      // The climate of a place goes to the first place: it is in the bar now and Radar is only in the Menu
      for (let step = 0; step < 4; step++)
        await move(page, 'climate', 'up').click()
      await pressMenuTab(page)
      await expect(sheet(page)).toBeVisible()
      // the sheet opens by scaling in (Nuxt UI's scale-in, from 95 %): its marks are measured once it has come to rest, not part-way
      await expect.poll(() => sheet(page).evaluate(el => getComputedStyle(el).transform)).toBe('none')
      const expected = ['climate', 'forecast', 'explorer', 'stripes', 'radar', 'compare', 'history', 'map', 'kostra', 'query']
      await expect.poll(() => sheetOrder(page)).toEqual(expected)
      expect(await sheetTools(page).evaluateAll(items => items.map(item => item.querySelector('a')!.dataset.group))).toEqual(['bar', 'bar', 'bar', 'bar', 'menu', 'menu', 'menu', 'menu', 'menu', 'menu'])
      // no heading says where a tool is: the words are visually hidden, and they are part of the link's name (a browser may put a space before the comma)
      await expect(sheet(page).getByRole('link', { name: new RegExp(`^${en.nav.climate} ?, ${en.shell.toolInBar}$`) })).toBeVisible()
      await expect(sheet(page).getByRole('link', { name: new RegExp(`^${en.nav.radar} ?, ${en.shell.toolMenuOnly}$`) })).toBeVisible()
      await expect(sheet(page).locator('h3')).toHaveCount(0)
      // two lines of two colours: both drawn and narrow; the bar's the stronger against the sheet and the longer, so
      // that the groups differ by shape as well as by colour (WCAG 1.4.1)
      const marks = await sheetTools(page).evaluateAll((items) => {
        const channels = (colour: string) => (colour.match(/[\d.]+/g) ?? []).slice(0, 3).map(Number)
        const luminance = (colour: string) => {
          const [r, g, b] = channels(colour).map(c => c / 255).map(c => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4))
          return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!
        }
        const contrast = (a: string, b: string) => {
          const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x)
          return (hi! + 0.05) / (lo! + 0.05)
        }
        const ground = getComputedStyle(items[0]!.closest('[role="dialog"]')!).backgroundColor
        return items.map((item) => {
          const mark = item.querySelector('.tool-mark')!
          const box = mark.getBoundingClientRect()
          const colour = getComputedStyle(mark).backgroundColor
          return { colour, width: Math.round(box.width), height: box.height, contrast: contrast(colour, ground) }
        })
      })
      expect(new Set(marks.slice(0, 4).map(mark => mark.colour)).size).toBe(1)
      expect(marks[4]!.colour).not.toBe(marks[0]!.colour)
      expect(marks[0]!.contrast, 'the bar line against the sheet').toBeGreaterThanOrEqual(3)
      expect(marks[4]!.contrast, 'the menu-only line against the sheet').toBeGreaterThanOrEqual(3)
      expect(marks[0]!.contrast, 'the bar line is the stronger').toBeGreaterThan(marks[4]!.contrast)
      for (const mark of marks) {
        expect(mark.width).toBe(3)
        expect(mark.colour).not.toBe('rgba(0, 0, 0, 0)')
      }
      // the bar line is 1.25 rem and the menu-only one 0.75 rem
      expect(marks[0]!.height).toBeCloseTo(20, 0)
      expect(marks[4]!.height).toBeCloseTo(12, 0)
      expect(marks[4]!.height).toBeLessThan(marks[0]!.height)
      // the chooser's dashed line is in the bar's colour
      await page.keyboard.press('Escape')
      await expect(sheet(page)).toBeHidden()
      const line = await chooser(page).getByTestId('bar-group-menu').evaluate(node => getComputedStyle(node).borderTopColor)
      expect(line).toBe(marks[0]!.colour)
    })
  }

  test('follows a move made in the settings, and keeps its order across a reload', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/settings', { settings: settingsWith(DEFAULT_ORDER) })
    await pressMenuTab(page)
    await expect.poll(() => sheetOrder(page)).toEqual(DEFAULT_ORDER)
    await page.keyboard.press('Escape')
    await move(page, 'stripes', 'up').click()
    await move(page, 'stripes', 'up').click()
    await pressMenuTab(page)
    await expect.poll(() => sheetOrder(page)).toEqual(['stripes', 'forecast', 'explorer', 'radar', 'climate', 'compare', 'history', 'map', 'kostra', 'query'])
    await page.reload()
    await pressMenuTab(page)
    await expect.poll(() => sheetOrder(page)).toEqual(['stripes', 'forecast', 'explorer', 'radar', 'climate', 'compare', 'history', 'map', 'kostra', 'query'])
  })
})

test.describe('a low phone, 320 x 568', () => {
  test.use({ viewport: { width: 320, height: 568 } })

  test('keeps the focus of every button and of Reset clear of the preview, forwards and back', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/settings')
    await walkFocus(page)
  })
})

test.describe('the preview of the bar', () => {
  test.use({ viewport: { width: 320, height: 640 } })

  // the names that the bar shows whole (Pronóstico, Explorador, Franjas climáticas) are not broken in the preview: its
  // labels wrap exactly as the bar's, so each is as tall as the one of the same tool in the bar at the foot
  for (const code of ['es', 'fr', 'it', 'pl', 'cs', 'de-hh']) {
    test(`${code}: wraps the names of the tools as the bar does, at 320 px`, async ({ page, baseURL }) => {
      await open(page, baseURL!, '/settings', { language: code })
      // the lines a label takes: its height over its line height, rounded (the heights are fractions of a pixel that
      // Firefox and Chrome round differently, 25.29998 and 25.30000, and a line is 12.65 px)
      const labels = await page.evaluate(() => {
        const measure = (selector: string) => [...document.querySelectorAll<HTMLElement>(selector)].map((label) => {
          const lineHeight = Number.parseFloat(getComputedStyle(label).lineHeight)
          return { text: label.textContent!.trim(), height: label.getBoundingClientRect().height, lines: Math.round(label.getBoundingClientRect().height / lineHeight) }
        })
        return { preview: measure('[data-testid="bar-preview"] .tabbar-label'), bar: measure('.app-tabbar .tabbar-label') }
      })
      // the four tools of both, in the same order; the Menu is the last of each
      expect(labels.preview.map(label => label.text)).toEqual(labels.bar.map(label => label.text))
      for (const [index, label] of labels.preview.entries())
        expect(label.lines, `${label.text}: the preview's label takes ${label.lines} lines (${label.height} px), the bar's ${labels.bar[index]!.lines} (${labels.bar[index]!.height} px)`).toBe(labels.bar[index]!.lines)
      // and it is as wide as the window, as the bar is
      const widths = await page.evaluate(() => ({
        preview: document.querySelector('[data-testid="bar-preview"]')!.getBoundingClientRect().width,
        bar: document.querySelector('.app-tabbar')!.getBoundingClientRect().width,
        right: document.querySelector('[data-testid="bar-preview"]')!.getBoundingClientRect().right,
        left: document.querySelector('[data-testid="bar-preview"]')!.getBoundingClientRect().left,
        window: document.documentElement.clientWidth,
      }))
      expect(Math.abs(widths.preview - widths.bar), `the preview is ${widths.preview} px wide, the bar ${widths.bar}`).toBeLessThan(1)
      // (the page itself is wider than the window in es, by its Reset button, which is not the preview)
      expect(widths.left).toBeGreaterThanOrEqual(-0.5)
      expect(widths.right).toBeLessThanOrEqual(widths.window + 0.5)
    })
  }
})

test.describe('the link to the chooser, in a browser', () => {
  test.use({ viewport: { width: 390, height: 844 } })

  test('takes the focus to the heading from the settings page itself, where only the address changes', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/settings')
    await pressMenuTab(page)
    await page.getByRole('dialog', { name: en.header.menu }).getByRole('link', { name: en.settings.bar.title }).click()
    await expect(page).toHaveURL(/\/settings#bar$/)
    await expect(page.getByRole('heading', { level: 2, name: en.settings.bar.title })).toBeFocused()
  })

  test('gives the focus back to the Menu tab where the reader is at the chooser already and nothing changes', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/settings#bar')
    await pressMenuTab(page)
    const sheet = page.getByRole('dialog', { name: en.header.menu })
    await sheet.getByRole('link', { name: en.settings.bar.title }).click()
    await expect(sheet).toBeHidden()
    await expect(menuTab(page)).toBeFocused()
  })

  test('leaves the sheet and the focus alone on a Ctrl-click, which opens the link in a tab of its own', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/radar')
    await pressMenuTab(page)
    const sheet = page.getByRole('dialog', { name: en.header.menu })
    const link = sheet.getByRole('link', { name: en.settings.bar.title })
    await link.focus()
    await link.click({ modifiers: ['Control'] })
    await expect(sheet).toBeVisible()
    await expect(page).toHaveURL(/\/radar/)
    expect(await page.evaluate(() => document.activeElement?.tagName)).not.toBe('BODY')
  })
})

test.describe('a scroll while a tool is dragged', () => {
  test.use({ viewport: { width: 390, height: 844 } })

  test('is followed by the preview, which is the drop that the release makes', async ({ page, baseURL }) => {
    await open(page, baseURL!, '/settings')
    await showList(page)
    const from = await middle(handle(page, 'history'))
    const to = await middle(row(page, 'explorer'))
    await page.mouse.move(from.x, from.y)
    await page.mouse.down()
    await page.mouse.move(to.x, to.y, { steps: 10 })
    expect(await previewTexts(page)).toEqual(names(['forecast', 'history', 'explorer', 'stripes']))
    // the wheel turns with the pointer where it is: the rows move, the pointer does not
    await page.mouse.wheel(0, 130)
    await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(100)
    // the scroll may take a moment to arrive; the preview follows it
    await expect.poll(() => previewTexts(page)).not.toEqual(names(['forecast', 'history', 'explorer', 'stripes']))
    await page.waitForTimeout(300)
    const shown = await previewTexts(page)
    await page.mouse.up()
    const stored_ = (await stored(page)) as string[]
    expect(stored_.slice(0, 4).map(tool => NAMES[tool])).toEqual(shown)
  })
})
