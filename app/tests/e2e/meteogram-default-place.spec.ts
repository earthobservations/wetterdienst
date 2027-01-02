import type { Page } from '@playwright/test'
import { expect, test } from '@playwright/test'
import { ApiFailure, mockBackend } from './accessibility/mock-backend'
import { copiedText, stubClipboard } from './clipboard'
import { gotoWaitsForHydration, hydrated } from './hydration'

// The Forecast opens on the reader's default place where its address names none (GH-4877): the address stays as it is until the reader picks something, and
// nothing of it loads a map. What only a browser can say: the address, the history, the first thing painted, the tiles asked for and what a shared link holds.

gotoWaitsForHydration(test)

const BERLIN = { id: 'b', kind: 'station', name: 'BERLIN-TEMPELHOF', origin: 'BERLIN-TEMPELHOF', region: null, latitude: 52.47, longitude: 13.4, station: { provider: 'dwd', network: 'mosmix', id: '10384' } }
const HOME = { id: 'h', kind: 'town', name: 'Home', origin: 'Neukölln', region: 'Berlin, Germany', latitude: 52.48, longitude: 13.43 }
const FAR = { id: 'f', kind: 'town', name: 'Nairobi', origin: 'Nairobi', region: 'Kenya', latitude: -1.28, longitude: 36.82 }
const GONE = { ...BERLIN, id: 'g', name: 'Old station', origin: 'Old station', station: { provider: 'dwd', network: 'mosmix', id: 'X999' } }

/** The list as it is kept, put there once for the test: a later page of it keeps what the test has done since */
async function saved(page: Page, ...places: object[]) {
  await page.addInitScript((list) => {
    if (sessionStorage.getItem('seeded'))
      return
    sessionStorage.setItem('seeded', '1')
    localStorage.setItem('wd-places', JSON.stringify({ v: 1, default: (list[0] as { id: string }).id, places: list }))
  }, places)
}

const search = (page: Page) => new URL(page.url()).search
const line = (page: Page) => page.getByTestId('forecast-station-line')
const note = (page: Page) => page.getByTestId('forecast-default-place')
const examples = (page: Page) => page.getByTestId('tool-examples')
const push = (page: Page, to: string) => page.evaluate(path => (window as unknown as { useNuxtApp: () => { $router: { push: (to: string) => unknown } } }).useNuxtApp().$router.push(path), to)

test.use({ viewport: { width: 390, height: 844 } })

for (const [what, entry, named] of [['station', BERLIN, 'BERLIN-TEMPELHOF'], ['town', HOME, 'Neukölln (BERLIN'], ['station the network no longer has', GONE, 'Old station (']] as const) {
  test(`opens on a default ${what}, with the address as it was`, async ({ page, baseURL }) => {
    const backend = await mockBackend(page, baseURL!)
    const console: string[] = []
    page.on('console', message => console.push(message.text()))
    await saved(page, entry)
    // what stood on the page at any moment, also for a frame: the empty tool is never shown on the way
    await page.addInitScript(() => {
      new MutationObserver(() => {
        if (document.querySelector('[data-testid="tool-examples"], [data-testid="tool-placeholder"]'))
          (window as unknown as { __empty: boolean }).__empty = true
      }).observe(document, { childList: true, subtree: true })
    })
    await page.goto('/meteogram')
    await expect(line(page)).toContainText(named, { timeout: 30_000 })
    await expect(page.getByTestId('meteogram-warnings-note')).toBeVisible()
    await expect(note(page)).toContainText('Your default place')
    await expect(note(page).getByRole('link', { name: 'My places' })).toHaveAttribute('href', '/places')
    await expect(page.getByTestId('forecast-picker')).toBeHidden()
    await backend.idle()
    expect(search(page)).toBe('')
    expect(await page.evaluate(() => (window as unknown as { __empty?: boolean }).__empty)).toBeUndefined()
    expect(console.filter(text => /hydrat/i.test(text))).toEqual([])
  })
}

test('says that no forecast station is near a default place abroad, and shows none as its own', async ({ page, baseURL }) => {
  await mockBackend(page, baseURL!)
  await saved(page, FAR)
  await page.goto('/meteogram')
  await expect(page.getByTestId('forecast-picker')).toContainText('Nairobi', { timeout: 30_000 })
  await expect(note(page)).toBeVisible()
  await expect(line(page)).toHaveCount(0)
  await expect(examples(page)).toHaveCount(0)
  expect(search(page)).toBe('')
})

test('is as before with no saved place', async ({ page, baseURL }) => {
  await mockBackend(page, baseURL!)
  await page.goto('/meteogram')
  await expect(examples(page)).toBeVisible()
  await expect(page.getByTestId('tool-placeholder')).toBeVisible()
  await expect(note(page)).toHaveCount(0)
  await expect(line(page)).toHaveCount(0)
})

test('is as before where the browser blocks its storage', async ({ page, baseURL }) => {
  await mockBackend(page, baseURL!)
  await page.addInitScript(() => {
    const blocked = () => {
      throw new DOMException('blocked', 'SecurityError')
    }
    for (const key of ['getItem', 'setItem', 'removeItem'] as const)
      Storage.prototype[key] = blocked
  })
  await page.goto('/meteogram')
  await expect(examples(page)).toBeVisible()
  await expect(note(page)).toHaveCount(0)
})

test('lets a link that names a station or a place win', async ({ page, baseURL }) => {
  await mockBackend(page, baseURL!)
  await saved(page, HOME)
  await page.goto('/meteogram?station=10147')
  await expect(line(page)).toContainText('HAMBURG', { timeout: 30_000 })
  await expect(note(page)).toHaveCount(0)
  await page.goto('/meteogram?lat=53.5500&lon=9.9900&placeName=Altona')
  await expect(line(page)).toContainText('Altona (HAMBURG', { timeout: 30_000 })
  await expect(note(page)).toHaveCount(0)
})

test('writes the address once the reader picks a run, and drops the line', async ({ page, baseURL }) => {
  await mockBackend(page, baseURL!)
  await saved(page, BERLIN)
  await page.goto('/meteogram')
  await expect(note(page)).toBeVisible({ timeout: 30_000 })
  await page.locator('#meteogram-run').selectOption({ index: 1 })
  await expect(note(page)).toHaveCount(0)
  await expect.poll(() => search(page)).toMatch(/station=10384&issue=/)
})

test('writes the address once the reader picks a station, the shown one too', async ({ page, baseURL }) => {
  await mockBackend(page, baseURL!)
  await page.addInitScript(() => localStorage.setItem('wd-station-picker', JSON.stringify({ forecast: 'list' })))
  await saved(page, BERLIN)
  await page.goto('/meteogram')
  await expect(note(page)).toBeVisible({ timeout: 30_000 })
  await page.getByTestId('forecast-station-change').click()
  expect(search(page)).toBe('')
  await page.getByTestId('station-picker').locator('button[aria-haspopup="listbox"]').first().click()
  await page.keyboard.type('MUENCHEN')
  await expect(page.getByRole('listbox').getByRole('option')).toHaveCount(1)
  await page.keyboard.press('Enter')
  await expect(line(page)).toContainText('MUENCHEN-STADT')
  await expect(note(page)).toHaveCount(0)
  await expect.poll(() => search(page)).toMatch(/^\?station=\d+$/)
})

test('comes back to the default place with Back, and from another tool', async ({ page, baseURL }) => {
  await mockBackend(page, baseURL!)
  await saved(page, BERLIN)
  await page.goto('/meteogram')
  await expect(note(page)).toBeVisible({ timeout: 30_000 })
  await push(page, '/meteogram?station=10147')
  await expect(line(page)).toContainText('HAMBURG')
  await expect(note(page)).toHaveCount(0)
  await page.goBack()
  await expect(line(page)).toContainText('BERLIN-TEMPELHOF')
  await expect(note(page)).toBeVisible()
  expect(search(page)).toBe('')
  await page.goForward()
  await expect(line(page)).toContainText('HAMBURG')
  await expect(note(page)).toHaveCount(0)
  // the tab of the tool one is in keeps its address (GH-4853): from another tool it leads to the bare page
  await page.getByRole('navigation').getByRole('link', { name: 'Explorer' }).click()
  await expect(page).toHaveURL(/\/explorer/)
  await page.getByRole('navigation').getByRole('link', { name: 'Forecast' }).click()
  await expect(line(page)).toContainText('BERLIN-TEMPELHOF')
  await expect(note(page)).toBeVisible()
  expect(search(page)).toBe('')
})

for (const [what, entry] of [['a station', BERLIN], ['a town', HOME]] as const) {
  for (const [to, query, shown] of [
    ['a station and a place', '?station=10147&lat=53.5500&lon=9.9900&placeName=Altona', 'Altona (HAMBURG'],
    ['a place with no forecast station near', '?lat=-1.2800&lon=36.8200&placeName=Nairobi', 'Nairobi'],
  ] as const) {
    test(`takes ${to} over from ${what} as the default, on a step forward, and leaves its address`, async ({ page, baseURL }) => {
      const backend = await mockBackend(page, baseURL!)
      await saved(page, entry)
      await page.goto('/meteogram')
      await expect(note(page)).toBeVisible({ timeout: 30_000 })
      await push(page, `/meteogram${query}`)
      // once the page has what the address names, as a reader who steps back would
      await expect(page.locator('[data-tour="forecast-station"]')).toContainText(shown)
      await backend.idle()
      await page.goBack()
      await expect(note(page)).toBeVisible()
      await page.goForward()
      await expect(page.locator('[data-tour="forecast-station"]')).toContainText(shown)
      await expect(note(page)).toHaveCount(0)
      await backend.idle()
      await expect(page.locator('[data-tour="forecast-station"]')).not.toContainText(entry === HOME ? 'Neukölln' : 'BERLIN-TEMPELHOF (')
      expect(search(page)).toBe(query)
    })
  }
}

test('takes the view of a link to the station it shows from the default', async ({ page, baseURL }) => {
  await mockBackend(page, baseURL!)
  await saved(page, BERLIN)
  await page.goto('/meteogram')
  await expect(note(page)).toBeVisible({ timeout: 30_000 })
  await expect(page.getByRole('radio', { name: 'Compact' })).toBeChecked()
  await push(page, '/meteogram?station=10384&view=table')
  await expect(page.getByRole('radio', { name: 'Table' })).toBeChecked()
  await expect(note(page)).toHaveCount(0)
})

test('no longer calls a place the default once it is taken out of the list', async ({ page, baseURL }) => {
  await mockBackend(page, baseURL!)
  await saved(page, BERLIN)
  await page.goto('/meteogram')
  await expect(note(page)).toBeVisible({ timeout: 30_000 })
  await line(page).getByRole('button', { name: /sav/i }).click()
  await expect(note(page)).toHaveCount(0)
  await expect(line(page)).toContainText('BERLIN-TEMPELHOF')
  expect(search(page)).toBe('')
})

test('keeps the address and asks again after a lookup that failed', async ({ page, baseURL }) => {
  let down = true
  const backend = await mockBackend(page, baseURL!)
  const stations = backend.handlers.stations!
  backend.handlers.stations = (url, route) => down && url.searchParams.get('stations') === '10384' ? new ApiFailure(503, 'busy') : stations(url, route)
  await saved(page, BERLIN)
  await page.goto('/meteogram')
  await expect(page.getByTestId('forecast-station-outage-text')).toHaveText('The station of your default place could not be looked up just now.', { timeout: 30_000 })
  expect(search(page)).toBe('')
  down = false
  await page.getByTestId('forecast-station-retry').click()
  await expect(line(page)).toContainText('BERLIN-TEMPELHOF')
  await expect(note(page)).toBeVisible()
  expect(search(page)).toBe('')
})

test('takes the pick of the station it shows as the reader\'s own', async ({ page, baseURL }) => {
  await mockBackend(page, baseURL!)
  await page.addInitScript(() => localStorage.setItem('wd-station-picker', JSON.stringify({ forecast: 'list' })))
  await saved(page, BERLIN)
  await page.goto('/meteogram')
  await expect(note(page)).toBeVisible({ timeout: 30_000 })
  await page.getByTestId('forecast-station-change').click()
  await page.getByTestId('station-picker').locator('button[aria-haspopup="listbox"]').first().click()
  await page.keyboard.type('BERLIN-TEMPELHOF')
  await expect(page.getByRole('listbox').getByRole('option')).toHaveCount(1)
  await page.keyboard.press('Enter')
  await expect(note(page)).toHaveCount(0)
  await expect.poll(() => search(page)).toBe('?station=10384')
})

test('takes the only match by Enter where the stations arrive after the text is typed', async ({ page, baseURL }) => {
  const backend = await mockBackend(page, baseURL!)
  const stations = backend.handlers.stations!
  let release = () => {}
  const held = new Promise<void>((resolve) => {
    release = resolve
  })
  backend.handlers.stations = async (url, route) => {
    // the whole list of the picker, not the look-up of the one station
    if (!url.searchParams.has('stations'))
      await held
    return stations(url, route)
  }
  await page.addInitScript(() => localStorage.setItem('wd-station-picker', JSON.stringify({ forecast: 'list' })))
  await saved(page, BERLIN)
  await page.goto('/meteogram')
  await expect(note(page)).toBeVisible({ timeout: 30_000 })
  await page.getByTestId('forecast-station-change').click()
  await page.getByTestId('station-picker').locator('button[aria-haspopup="listbox"]').first().click()
  await page.keyboard.type('BERLIN-TEMPELHOF')
  release()
  const option = page.getByRole('listbox').getByRole('option')
  await expect(option).toHaveCount(1)
  // drawn with the station it shows as the one match, and with the highlight on none
  await expect(option).toHaveAttribute('aria-selected', 'true')
  await expect(option).not.toHaveAttribute('data-highlighted')
  // not with a modifier, as on a highlighted row
  await page.keyboard.press('Control+Enter')
  await expect(page.getByRole('listbox')).toBeVisible()
  await expect(note(page)).toBeVisible()
  await page.keyboard.press('Enter')
  await expect(note(page)).toHaveCount(0)
  await expect.poll(() => search(page)).toBe('?station=10384')
})

test('takes a step back while the answer for the view being left arrives', async ({ page, baseURL }) => {
  const backend = await mockBackend(page, baseURL!)
  const stations = backend.handlers.stations!
  let release = () => {}
  const held = new Promise<void>((resolve) => {
    release = resolve
  })
  backend.handlers.stations = async (url, route) => {
    if (url.searchParams.get('stations') === '10147')
      await held
    return stations(url, route)
  }
  await saved(page, BERLIN)
  await page.goto('/meteogram')
  await expect(note(page)).toBeVisible({ timeout: 30_000 })
  await push(page, '/meteogram?station=10147')
  // the router is held between the browser's step and the route's change, and the station of the view being left is answered in between
  await page.evaluate(() => {
    const held = window as unknown as { useNuxtApp: () => { $router: { beforeResolve: (guard: () => Promise<void>) => () => void } }, __step?: () => void }
    const remove = held.useNuxtApp().$router.beforeResolve(() => new Promise<void>((resolve) => {
      held.__step = () => {
        remove()
        resolve()
      }
    }))
  })
  await page.evaluate(() => history.back())
  await expect.poll(() => page.evaluate(() => !!(window as unknown as { __step?: () => void }).__step)).toBe(true)
  release()
  await expect(line(page)).toContainText('HAMBURG')
  await page.evaluate(() => (window as unknown as { __step: () => void }).__step())
  await expect(note(page)).toBeVisible()
  await expect(line(page)).toContainText('BERLIN-TEMPELHOF')
  expect(search(page)).toBe('')
})

test('takes a step back while the snow forecast of the view being left arrives', async ({ page, baseURL }) => {
  const backend = await mockBackend(page, baseURL!)
  const stations = backend.handlers.stations!
  let release = () => {}
  const held = new Promise<void>((resolve) => {
    release = resolve
  })
  let asked = false
  // from the start: the list of the stations with a snow forecast is asked for once and shared by every station
  backend.handlers.stations = async (url, route) => {
    if (url.searchParams.get('parameters') === 'hourly/snow') {
      asked = true
      await held
    }
    return stations(url, route)
  }
  await saved(page, BERLIN)
  await page.goto('/meteogram')
  await expect(note(page)).toBeVisible({ timeout: 30_000 })
  await push(page, '/meteogram?station=10147')
  await expect(line(page)).toContainText('HAMBURG')
  await expect.poll(() => asked).toBe(true)
  await page.evaluate(() => {
    const held = window as unknown as { useNuxtApp: () => { $router: { beforeResolve: (guard: () => Promise<void>) => () => void } }, __step?: () => void }
    const remove = held.useNuxtApp().$router.beforeResolve(() => new Promise<void>((resolve) => {
      held.__step = () => {
        remove()
        resolve()
      }
    }))
  })
  await page.evaluate(() => history.back())
  await expect.poll(() => page.evaluate(() => !!(window as unknown as { __step?: () => void }).__step)).toBe(true)
  release()
  await page.waitForTimeout(500)
  await page.evaluate(() => (window as unknown as { __step: () => void }).__step())
  await expect(note(page)).toBeVisible()
  await expect(line(page)).toContainText('BERLIN-TEMPELHOF')
  expect(search(page)).toBe('')
})

test('lets the search be opened while the default place is looked up, and the reader\'s pick win', async ({ page, baseURL }) => {
  const backend = await mockBackend(page, baseURL!)
  const stations = backend.handlers.stations!
  let release = () => {}
  const held = new Promise<void>((resolve) => {
    release = resolve
  })
  backend.handlers.stations = async (url, route) => {
    if (url.searchParams.get('stations') === '10384')
      await held
    return stations(url, route)
  }
  await page.addInitScript(() => localStorage.setItem('wd-station-picker', JSON.stringify({ forecast: 'list' })))
  await saved(page, BERLIN)
  await page.goto('/meteogram')
  await expect(line(page)).toContainText('BERLIN-TEMPELHOF')
  await page.getByTestId('forecast-station-change').click()
  await page.getByTestId('station-picker').locator('button[aria-haspopup="listbox"]').first().click()
  await page.keyboard.type('MUENCHEN')
  await expect(page.getByRole('listbox').getByRole('option')).toHaveCount(1)
  await page.keyboard.press('Enter')
  release()
  await backend.idle()
  await expect(line(page)).toContainText('MUENCHEN-STADT')
  await expect(note(page)).toHaveCount(0)
})

test('drops the default town for a link to the station it shows', async ({ page, baseURL }) => {
  await mockBackend(page, baseURL!)
  await saved(page, HOME)
  await page.goto('/meteogram')
  await expect(line(page)).toContainText('Neukölln (BERLIN', { timeout: 30_000 })
  const id = (await page.getByTestId('meteogram-warnings-note').isVisible()) && (await page.locator('h2 + span').last().textContent())!.replace(/\D/g, '')
  await push(page, `/meteogram?station=${id}`)
  await expect(line(page)).not.toContainText('Neukölln')
  await expect(note(page)).toHaveCount(0)
})

test('opens on the visit\'s default where the browser takes no more writes', async ({ page, baseURL }) => {
  await mockBackend(page, baseURL!)
  await saved(page, BERLIN, { ...HOME, id: 'h' })
  await page.goto('/places')
  await page.evaluate(() => {
    Storage.prototype.setItem = () => {
      throw new DOMException('full', 'QuotaExceededError')
    }
  })
  await page.getByRole('button', { name: 'Actions for Home' }).click()
  await page.getByRole('menuitem', { name: 'Make default' }).click()
  await push(page, '/meteogram')
  await expect(line(page)).toContainText('Neukölln', { timeout: 30_000 })
  await expect(note(page)).toBeVisible()
})

test.describe('with a mouse', () => {
  test.use({ viewport: { width: 1280, height: 900 } })

  test('copies links that carry the place, and says so', async ({ page, baseURL }) => {
    await mockBackend(page, baseURL!)
    await stubClipboard(page)
    await saved(page, HOME)
    await page.goto('/meteogram')
    await expect(page.getByTestId('copy-image-address')).toBeVisible({ timeout: 30_000 })
    await page.getByTestId('share-button').click()
    await expect(page.getByText('It opens this page with the place shown and the choices the address holds.').first()).toBeVisible()
    const link = new URL(await copiedText(page))
    expect(link.searchParams.get('station')).toBeTruthy()
    expect(link.searchParams.get('placeName')).toBe('Neukölln')
    // never the reader's own name for the place
    expect(link.href).not.toContain('Home')
    await page.getByTestId('copy-image-address').click()
    await expect.poll(() => copiedText(page)).toContain(`/meteogram.svg?station=${link.searchParams.get('station')}`)
    expect(search(page)).toBe('')
  })

  test('hands out no saved place from the tour', async ({ page, baseURL }) => {
    await mockBackend(page, baseURL!)
    await stubClipboard(page)
    await saved(page, HOME)
    await page.goto('/meteogram')
    await expect(note(page)).toBeVisible({ timeout: 30_000 })
    await page.getByTestId('tour-start').click()
    await expect(page.getByTestId('tour-hint')).toBeVisible()
    // the button is behind the tour's hint for a mouse; a press of it all the same
    await page.getByTestId('share-button').dispatchEvent('click')
    await expect.poll(() => copiedText(page)).toMatch(/\/meteogram$/)
  })

  test('shows the tour its example, and the default place again after it', async ({ page, baseURL }) => {
    await mockBackend(page, baseURL!)
    await saved(page, BERLIN)
    await page.goto('/meteogram')
    await expect(note(page)).toBeVisible({ timeout: 30_000 })
    await page.getByTestId('tour-start').click()
    await expect(page.getByTestId('tour-hint')).toBeVisible()
    await expect(note(page)).toHaveCount(0)
    await page.getByTestId('tour-end').click()
    await expect(line(page)).toContainText('BERLIN-TEMPELHOF')
    await expect(note(page)).toBeVisible()
    expect(search(page)).toBe('')
  })
})

for (const [what, entry] of [['a station', BERLIN], ['a place abroad', FAR]] as const) {
  test(`asks for no map tile by itself for ${what}, where the map was the view last used`, async ({ page, baseURL }) => {
    const backend = await mockBackend(page, baseURL!)
    const tiles: string[] = []
    page.on('request', (request) => {
      if (/tile\.openstreetmap/.test(request.url()))
        tiles.push(request.url())
    })
    await page.addInitScript(() => localStorage.setItem('wd-station-picker', JSON.stringify({ forecast: 'map' })))
    await saved(page, entry)
    await page.goto('/meteogram')
    await expect(note(page)).toBeVisible({ timeout: 30_000 })
    await backend.idle()
    await page.waitForTimeout(1000)
    await expect(page.locator('.leaflet-container')).toHaveCount(0)
    expect(tiles).toEqual([])
    // the list is the view shown, and what was remembered stays
    expect(await page.evaluate(() => localStorage.getItem('wd-station-picker'))).toContain('map')
    if (entry === BERLIN) {
      await page.getByTestId('forecast-station-change').click()
      await expect(page.locator('.leaflet-container')).toBeVisible({ timeout: 30_000 })
      await expect.poll(() => tiles.length).toBeGreaterThan(0)
    }
  })
}

test('leaves the widget as it is', async ({ page, baseURL }) => {
  const backend = await mockBackend(page, baseURL!)
  const asked: string[] = []
  page.on('request', request => asked.push(request.url()))
  await saved(page, BERLIN)
  await page.goto('/widget')
  await hydrated(page)
  await backend.idle()
  expect(asked.filter(url => url.includes('/api/values') || url.includes('/api/stations'))).toEqual([])
})
