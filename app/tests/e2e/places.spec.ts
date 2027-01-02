import type { Page } from '@playwright/test'
import { expect, test } from '@playwright/test'
import { mockBackend } from './accessibility/mock-backend'
import { gotoWaitsForHydration } from './hydration'
import { expectAtLeastPx } from './target-size'

// "My places" (GH-4793) through the running app, with the backend, the place search and the map's tiles answered in the browser (the accessibility spec's mock):
// a place found by its name is saved; rename, reorder, default and remove with Undo; the limit of ten; two tabs; a browser whose storage is blocked or full;
// a marker of the map chosen; the ways to the page on a phone and a wide screen; and the tools' examples, which are back once the last place is removed.

gotoWaitsForHydration(test)

test.use({ locale: 'en-US', viewport: { width: 1280, height: 900 } })

const hamburg = { id: 'p1', kind: 'station', name: 'Hamburg-Fuhlsbüttel', region: 'Hamburg', latitude: 53.6332, longitude: 9.9881, station: { provider: 'dwd', network: 'observation', id: '01975' } }
const tuttlingen = { id: 'p2', kind: 'town', name: 'Tuttlingen', region: 'Baden-Württemberg, Germany', latitude: 47.9847, longitude: 8.8186 }
const passau = { id: 'p3', kind: 'town', name: 'Passau', region: 'Bayern, Germany', latitude: 48.5667, longitude: 13.4319 }
const town = (index: number) => ({ id: `t${index}`, kind: 'town', name: `Town ${index}`, region: null, latitude: 47 + index / 2, longitude: 7 + index / 2 })

async function withSaved(page: Page, places: unknown[]) {
  await page.addInitScript((list) => {
    try {
      if (!localStorage.getItem('wd-places') && !sessionStorage.getItem('saved-places-seeded')) {
        localStorage.setItem('wd-places', JSON.stringify({ v: 1, default: null, places: list }))
        sessionStorage.setItem('saved-places-seeded', '1')
      }
    }
    catch {}
  }, places)
}

const kept = (page: Page) => page.evaluate(() => (JSON.parse(localStorage.getItem('wd-places') ?? '{"places":[]}').places as Array<{ name: string }>).map(place => place.name))
const names = (page: Page) => page.locator('article h3')
const entry = (page: Page, name: string) => page.getByRole('article', { name })
const notice = (page: Page) => page.getByRole('region', { name: /Notifications/ }).locator('li[data-slot="base"]').first()
const status = (page: Page) => page.getByTestId('places-status')
/** The hosts the app's tiles come from (`{s}.tile.openstreetmap.org`, utils/map-tiles.ts) */
const TILE_HOSTS = new Set(['a', 'b', 'c'].map(server => `${server}.tile.openstreetmap.org`))

/** The map's tiles, which are asked of OpenStreetMap: the mock answers them, and no request leaves the machine */
function tileRequests(page: Page) {
  const asked: string[] = []
  page.on('request', request => TILE_HOSTS.has(new URL(request.url()).hostname) && asked.push(request.url()))
  return asked
}

async function act(page: Page, name: string, item: string) {
  await page.getByRole('button', { name: `Actions for ${name}` }).click()
  await page.getByRole('menuitem', { name: item }).click()
  await expect(page.getByRole('menu')).toHaveCount(0)
}

/** Types into the search of the page and takes the place of the mock's answer */
async function pickBadToelz(page: Page) {
  // the list of a pick before is gone: a press while it goes closes it for good
  await expect(page.getByRole('listbox')).toHaveCount(0)
  await page.getByTestId('place-field').click()
  await expect(page.locator('input:focus')).toBeVisible()
  await page.keyboard.type('bad t', { delay: 20 })
  await page.getByRole('option', { name: /Bad Tölz/ }).first().click()
}

test('has no map and asks for no tile while nothing is saved; a place picked in the search is saved, and the map comes with it', async ({ page, baseURL }) => {
  await mockBackend(page, baseURL!)
  const tiles = tileRequests(page)
  await page.goto('/places')
  await expect(page.getByTestId('places-empty')).toBeVisible()
  await expect(page.getByTestId('places-map')).toHaveCount(0)
  expect(tiles).toEqual([])

  await pickBadToelz(page)
  await expect(entry(page, 'Bad Tölz')).toBeVisible()
  await expect(status(page)).toHaveText('Saved: Bad Tölz.')
  expect(await kept(page)).toEqual(['Bad Tölz'])
  // the field is empty again
  await expect(page.getByTestId('place-field')).toHaveText('The name of a place …')
  await expect(page.getByTestId('places-map').locator('.saved-place-mark')).toHaveCount(1)
  await expect.poll(() => tiles.length).toBeGreaterThan(0)

  // the same place again is not a second entry
  await pickBadToelz(page)
  await expect(status(page)).toHaveText('Bad Tölz is in your list already.')
  expect(await kept(page)).toEqual(['Bad Tölz'])
})

test('renames, reorders, makes the default and removes with Undo, by the keyboard too, and keeps it over a reload', async ({ page, baseURL }) => {
  await withSaved(page, [hamburg, tuttlingen, passau])
  await mockBackend(page, baseURL!)
  await page.goto('/places')
  await expect(names(page)).toHaveText(['Hamburg-Fuhlsbüttel', 'Tuttlingen', 'Passau'])

  // rename, by the keyboard: the field takes the focus when the menu has closed, and the menu's button has it after
  await page.getByRole('button', { name: 'Actions for Tuttlingen' }).focus()
  await page.keyboard.press('Enter')
  await page.getByRole('menuitem', { name: 'Rename' }).press('Enter')
  await expect(page.getByRole('textbox', { name: 'New name for Tuttlingen' })).toBeFocused()
  await page.keyboard.type('Work')
  await page.keyboard.press('Enter')
  await expect(status(page)).toHaveText('Renamed to Work.')
  await expect(page.getByRole('button', { name: 'Actions for Work' })).toBeFocused()

  await act(page, 'Work', 'Move up')
  await expect(names(page)).toHaveText(['Work', 'Hamburg-Fuhlsbüttel', 'Passau'])
  await expect(status(page)).toHaveText('Work is now number 1 of 3.')
  await expect(page.getByRole('button', { name: 'Actions for Work' })).toBeFocused()

  await act(page, 'Passau', 'Make default')
  await expect(entry(page, 'Passau')).toContainText('default')

  await act(page, 'Passau', 'Remove')
  await expect(names(page)).toHaveText(['Work', 'Hamburg-Fuhlsbüttel'])
  await expect(notice(page)).toContainText('Removed: Passau.')
  await notice(page).getByRole('button', { name: 'Undo' }).click()
  await expect(names(page)).toHaveText(['Work', 'Hamburg-Fuhlsbüttel', 'Passau'])
  await expect(entry(page, 'Passau')).toContainText('default')

  await page.reload()
  await expect(names(page)).toHaveText(['Work', 'Hamburg-Fuhlsbüttel', 'Passau'])
  await expect(entry(page, 'Passau')).toContainText('default')
})

test('keeps ten places: the tenth takes the search away and has the focus, and removing one brings it back', async ({ page, baseURL }) => {
  await withSaved(page, Array.from({ length: 9 }, (_, index) => town(index)))
  await mockBackend(page, baseURL!)
  await page.goto('/places')
  await pickBadToelz(page)
  await expect(page.getByTestId('places-full')).toContainText('10 places are saved')
  await expect(page.getByTestId('place-field')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Actions for Bad Tölz' })).toBeFocused()
  await act(page, 'Bad Tölz', 'Remove')
  await expect(page.getByTestId('place-field')).toBeVisible()
})

test('follows what another tab does', async ({ context, page, baseURL }) => {
  await withSaved(page, [hamburg, tuttlingen])
  await mockBackend(page, baseURL!)
  await page.goto('/places')
  const other = await context.newPage()
  await mockBackend(other, baseURL!)
  await other.goto('/places')
  await expect(names(other)).toHaveCount(2)
  await act(other, 'Tuttlingen', 'Remove')
  await expect(names(page)).toHaveText(['Hamburg-Fuhlsbüttel'])
  await act(page, 'Hamburg-Fuhlsbüttel', 'Remove')
  await expect(other.getByTestId('places-empty')).toBeVisible()
})

for (const [how, broken] of [['blocked', ['getItem', 'setItem', 'removeItem']], ['full', ['setItem']]] as const) {
  test(`works for the visit and says so where the browser's storage is ${how}`, async ({ page, baseURL }) => {
    await page.addInitScript((methods) => {
      for (const method of methods) {
        const original = Storage.prototype[method] as (...args: string[]) => unknown
        Storage.prototype[method] = function (this: Storage, ...args: string[]) {
          if (args[0] === 'wd-places')
            throw new DOMException('no room', 'QuotaExceededError')
          return original.apply(this, args) as never
        } as never
      }
    }, broken)
    await mockBackend(page, baseURL!)
    await page.goto('/places')
    await pickBadToelz(page)
    await expect(entry(page, 'Bad Tölz')).toBeVisible()
    await expect(page.getByTestId('places-not-kept')).toBeVisible()
  })
}

test('brings the entry of a marker that is chosen into view with the focus, by pointer and by keyboard, with the name shown at the marker', async ({ page, baseURL }) => {
  await page.setViewportSize({ width: 390, height: 700 })
  await withSaved(page, [hamburg, tuttlingen, passau])
  await mockBackend(page, baseURL!)
  await page.goto('/places')
  const map = page.getByRole('region', { name: 'Map of your places' })
  const marker = (name: string) => map.getByRole('button', { name })
  await map.scrollIntoViewIfNeeded()
  await expect(map.locator('.leaflet-tooltip')).toHaveCount(0)
  await marker('Tuttlingen').click()
  await expect(entry(page, 'Tuttlingen')).toBeFocused()
  await expect(entry(page, 'Tuttlingen')).toBeInViewport()

  await marker('Passau').focus()
  await expect(map.getByRole('tooltip', { name: 'Passau' })).toBeVisible()
  await page.keyboard.press('Enter')
  await expect(entry(page, 'Passau')).toBeFocused()
  await expect(entry(page, 'Passau')).toBeInViewport()
})

for (const input of ['mouse', 'touch'] as const) {
  test.describe(`a marker at the edge of the map, by ${input}`, () => {
    test.use({ viewport: { width: 390, height: 844 }, hasTouch: input === 'touch' })

    test('is chosen by one press', async ({ page, baseURL }) => {
      await withSaved(page, [hamburg, tuttlingen, passau])
      await mockBackend(page, baseURL!)
      await page.goto('/places')
      const map = page.getByTestId('places-map')
      const marker = map.getByRole('button', { name: 'Tuttlingen' })
      await map.evaluate(element => element.scrollIntoView({ block: 'center' }))
      // dragged until the marker stands at the map's left edge
      const box = (await map.boundingBox())!
      const from = (await marker.boundingBox())!
      const x = box.x + box.width / 2
      const y = box.y + 40
      await page.mouse.move(x, y)
      await page.mouse.down()
      await page.mouse.move(x - (from.x - box.x) + 2, y, { steps: 12 })
      // held still before the release, so that the map is not thrown on
      await page.waitForTimeout(200)
      await page.mouse.up()
      const at = (await marker.boundingBox())!
      expect(at.x - box.x).toBeLessThan(8)
      const point = { x: at.x + at.width / 2, y: at.y + at.height / 2 }
      if (input === 'touch')
        await page.touchscreen.tap(point.x, point.y)
      else
        await page.mouse.click(point.x, point.y)
      await expect(entry(page, 'Tuttlingen')).toBeFocused()
    })
  })
}

test('shows a marker\'s name inside the map, also where the marker stands at its edge', async ({ page, baseURL }) => {
  await page.setViewportSize({ width: 320, height: 700 })
  // no zoom animation, which a focus during it would measure against
  await page.emulateMedia({ reducedMotion: 'reduce' })
  // names longer than the map has room for on one side, the one in its middle too
  const named = [hamburg, tuttlingen, passau].map(place => ({ ...place, name: `${place.name}, where grandma and grandpa live by the old church` }))
  await withSaved(page, named)
  await mockBackend(page, baseURL!)
  await page.goto('/places')
  const map = page.getByTestId('places-map')
  await map.evaluate(element => element.scrollIntoView({ block: 'center' }))
  const inside = async (name: string) => {
    const tip = map.getByRole('tooltip', { name })
    await expect(tip).toBeVisible()
    const outer = (await map.boundingBox())!
    const box = (await tip.boundingBox())!
    expect(box.x).toBeGreaterThanOrEqual(outer.x)
    expect(box.y).toBeGreaterThanOrEqual(outer.y)
    expect(box.x + box.width).toBeLessThanOrEqual(outer.x + outer.width)
    expect(box.y + box.height).toBeLessThanOrEqual(outer.y + outer.height)
  }
  for (const { name } of named) {
    await map.getByRole('button', { name }).hover()
    await inside(name)
  }
  // zoomed in until the markers are out of view: Tab brings each back, with its name
  for (let step = 0; step < 3; step++)
    await map.getByRole('button', { name: 'Zoom in' }).click()
  await page.mouse.move(0, 0)
  for (const { name } of named) {
    await map.getByRole('button', { name }).focus()
    await inside(name)
  }
})

for (const [lang, word] of [['en', 'My places'], ['de', 'Meine Orte'], ['lb', 'Meng Plazen']] as const) {
  test(`has the map below the list and no sideways scroll at 320 px, with 44 px targets (${lang})`, async ({ page, baseURL }) => {
    await page.setViewportSize({ width: 320, height: 700 })
    await page.context().addCookies([{ name: 'wd_lang_pick', value: lang, url: baseURL! }])
    await withSaved(page, [hamburg, { ...tuttlingen, name: 'A place with a rather long name of the reader\'s own choosing' }])
    await mockBackend(page, baseURL!)
    await page.goto(`${lang === 'en' ? '' : `/${lang}`}/places`)
    await expect(page.getByRole('heading', { level: 1, name: word })).toBeVisible()
    await expect(page.locator('.saved-place-mark')).toHaveCount(2)
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true)
    const list = (await page.locator('article').last().boundingBox())!
    const map = (await page.getByTestId('places-map').boundingBox())!
    expect(map.y).toBeGreaterThan(list.y + list.height)
    for (const target of [page.locator('[data-place-menu]').first(), page.locator('article a').first()]) {
      const box = (await target.boundingBox())!
      expectAtLeastPx(box.height, 44, 'height of a target of an entry')
      expectAtLeastPx(box.width, 44, 'width of a target of an entry')
    }
  })
}

test('brings the tools\' examples back once the last place is removed, and hides them once one is saved (GH-4789)', async ({ page, baseURL }) => {
  await withSaved(page, [hamburg])
  await mockBackend(page, baseURL!)
  await page.setViewportSize({ width: 390, height: 844 })
  const goTo = (path: string) => page.evaluate(to => (document.querySelector('#__nuxt') as any).__vue_app__.config.globalProperties.$router.push(to), path)
  await page.goto('/meteogram')
  // the Forecast opens on the default place (GH-4877)
  await expect(page.getByTestId('forecast-default-place')).toBeVisible()
  await expect(page.getByTestId('tool-examples')).toHaveCount(0)

  await page.getByTestId('header-places').click()
  await act(page, 'Hamburg-Fuhlsbüttel', 'Remove')
  await expect(page.getByTestId('places-empty')).toBeVisible()
  // in the app, with no reload: the list is the one the page has just written
  await goTo('/meteogram')
  await expect(page.getByTestId('tool-examples')).toBeVisible()
  await goTo('/stripes')
  await expect(page.getByTestId('tool-examples')).toBeVisible()
  // and after a reload
  await page.reload()
  await expect(page.getByTestId('tool-examples')).toBeVisible()

  await goTo('/places')
  await pickBadToelz(page)
  await expect(entry(page, 'Bad Tölz')).toBeVisible()
  await goTo('/stripes')
  await expect(page.getByTestId('station-picker')).toBeVisible()
  await expect(page.getByTestId('tool-examples')).toHaveCount(0)
})

test('is reached by a star in the header on a phone', async ({ page, baseURL }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await mockBackend(page, baseURL!)
  await page.goto('/meteogram')
  await page.getByTestId('header-places').click()
  await expect(page).toHaveURL(/\/places$/)
  await expect(page.getByTestId('header-places')).toHaveAttribute('aria-current', 'page')
})

test('leaves the header of a phone with large browser text no wider than the screen: the star goes, and the Menu has the page', async ({ page, baseURL, browserName }) => {
  test.skip(browserName !== 'chromium', 'the browser\'s text size is set over CDP, which is Chromium\'s')
  await page.setViewportSize({ width: 360, height: 700 })
  // the browser's own text size, which the `rem` of a media query follows (a size set on the page's root would not)
  const session = await page.context().newCDPSession(page)
  await session.send('Page.setFontSizes', { fontSizes: { standard: 20 } })
  await mockBackend(page, baseURL!)
  await page.goto('/settings')
  expect(await page.evaluate(() => getComputedStyle(document.documentElement).fontSize)).toBe('20px')
  await expect(page.getByTestId('header-places')).toBeHidden()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)).toBe(true)
})

test('is reached on a wide screen from the More menu, where Compare keeps its tab, and from the picker; the header has no star', async ({ page, baseURL }) => {
  await withSaved(page, [hamburg])
  await page.addInitScript(() => localStorage.setItem('wd-station-picker', JSON.stringify({ forecast: 'list' })))
  await mockBackend(page, baseURL!)
  await page.goto('/meteogram')
  await expect(page.getByTestId('header-places')).toBeHidden()
  await expect(page.locator('nav.app-nav').getByRole('link', { name: 'Compare' })).toBeVisible()
  await page.getByTestId('nav-more-button').click()
  await page.getByTestId('nav-more-panel').getByRole('link', { name: /My places/ }).click()
  await expect(page).toHaveURL(/\/places$/)
  await expect(page.getByTestId('nav-more-button')).toHaveAttribute('aria-current', 'true')

  await page.goto('/meteogram')
  // the picker is folded on the default place (GH-4877)
  await page.getByTestId('forecast-station-change').click()
  await page.getByTestId('saved-places-button').click()
  await page.getByRole('menuitem', { name: 'My places' }).click()
  await expect(page).toHaveURL(/\/places$/)
})
