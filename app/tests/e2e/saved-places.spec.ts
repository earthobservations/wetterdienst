import type { Page } from '@playwright/test'
import { expect, test } from '@playwright/test'
import { askHandlers } from './accessibility/ask-backend'
import { mockBackend } from './accessibility/mock-backend'
import { rankedStations } from './accessibility/place-backend'
import { gotoWaitsForHydration } from './hydration'

// The saved places (GH-4618) through the running app, with the backend answered in the browser (the accessibility
// spec's mock, the stations ranked by a position as the REST API ranks them): two places saved in the forecast and
// switched between, a place of another network used by its position with the nearest station told (and none taken where
// it is too far), the place `wd-place` kept taken over on the home page, and the dropdown used by the keyboard alone.

// the server's page is on the screen before the script has taken it over (GH-4668): `goto` returns when it has
gotoWaitsForHydration(test)

test.use({ locale: 'en-US', viewport: { width: 1280, height: 900 } })

// The mock's climate list is a dozen stations, without Hamburg's, which DWD's has. A saved station that the list lacks is
// answered by the nearest one to it (GH-4881), so the list answers for 01975 where it is asked for by its id.
const HAMBURG_CLIMATE = { station_id: '01975', name: 'Hamburg-Fuhlsbüttel', region: 'Hamburg', latitude: 53.6332, longitude: 9.9881, elevation: 11, start_timestamp: '1936-01-01T00:00:00+00:00', end_timestamp: null }

async function backend(page: Page, baseURL: string) {
  const handlers = rankedStations(askHandlers([]))
  return mockBackend(page, baseURL, {
    ...handlers,
    stations: (url, route) => url.searchParams.get('network') === 'observation' && url.searchParams.get('stations') === '01975'
      ? { stations: [HAMBURG_CLIMATE] }
      : handlers.stations!(url, route),
  })
}

/** The places the browser keeps, as the app wrote them */
const keptPlaces = (page: Page) => page.evaluate(() => JSON.parse(localStorage.getItem('wd-places') ?? '{"places":[]}').places as Array<{ name: string, kind: string }>)

/** Puts a list into the browser before the app reads it, once (a reload must not put it back) */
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

const hamburgObservation = { id: 'p1', kind: 'station', name: 'Hamburg-Fuhlsbüttel', region: 'Hamburg', latitude: 53.6332, longitude: 9.9881, station: { provider: 'dwd', network: 'observation', id: '01975' } }
const tuttlingen = { id: 'p2', kind: 'town', name: 'Tuttlingen', region: 'Baden-Württemberg, Germany', latitude: 47.9847, longitude: 8.8186 }
const badToelz = { id: 'p3', kind: 'town', name: 'Bad Tölz', region: 'Bayern, Germany', latitude: 47.761, longitude: 11.5596 }
const kiel = { id: 'p4', kind: 'town', name: 'Kiel', region: 'Schleswig-Holstein, Germany', latitude: 54.3233, longitude: 10.1228 }

async function openMenu(page: Page) {
  await page.getByTestId('saved-places-button').click()
  await expect(page.getByRole('menu')).toBeVisible()
}

test.describe('the forecast', () => {
  test.beforeEach(async ({ page }) => {
    await page.addInitScript(() => localStorage.setItem('wd-station-picker', JSON.stringify({ forecast: 'list' })))
  })

  async function pickStation(page: Page, text: string, option: RegExp) {
    const picker = page.getByTestId('station-picker')
    await picker.locator('button[aria-haspopup="listbox"]').first().click()
    await page.keyboard.type(text, { delay: 20 })
    await page.getByRole('listbox').getByRole('option', { name: option }).first().click()
  }

  test('saves two stations with the Save control and switches between them', async ({ page, baseURL }) => {
    await backend(page, baseURL!)
    await page.goto('/meteogram')
    // nothing is saved: no dropdown of none, and no Save control before a station is shown
    await expect(page.getByTestId('saved-places-button')).toHaveCount(0)
    await expect(page.getByTestId('save-place')).toHaveCount(0)

    // the first station: picked in the search, then saved by the control beside its name
    await pickStation(page, 'hamburg', /HAMBURG-FUHLSBUETTEL/)
    await expect(page).toHaveURL(/station=10147/)
    await page.getByTestId('save-place').click()
    await expect(page.getByRole('button', { name: 'Saved: HAMBURG-FUHLSBUETTEL' })).toBeVisible()
    await expect(page.getByTestId('saved-places-button')).toHaveText('Saved places (1)')

    // the second: the picker is folded into the line of the first (GH-4877)
    await page.getByTestId('forecast-station-change').click()
    await pickStation(page, 'berlin', /BERLIN-TEMPELHOF/)
    await expect(page).toHaveURL(/station=10384/)
    await expect(page.getByTestId('save-place')).toHaveText('Save place')
    await page.getByTestId('save-place').click()
    await expect(page.getByTestId('saved-places-button')).toHaveText('Saved places (2)')
    expect((await keptPlaces(page)).map(place => place.name)).toEqual(['HAMBURG-FUHLSBUETTEL', 'BERLIN-TEMPELHOF'])

    // switching: each entry is a station of the forecast's own network, picked as it is
    await page.getByTestId('forecast-station-change').click()
    await openMenu(page)
    await page.getByRole('menuitem', { name: /^HAMBURG-FUHLSBUETTEL/ }).click()
    await expect(page).toHaveURL(/station=10147/)
    await expect(page.getByTestId('saved-places-result')).toHaveText('Picked HAMBURG-FUHLSBUETTEL.')
    // and what is shown is saved
    await expect(page.getByTestId('save-place')).toHaveText('Saved')
    await openMenu(page)
    await page.getByRole('menuitem', { name: /^BERLIN-TEMPELHOF/ }).click()
    await expect(page).toHaveURL(/station=10384/)
    await expect(page.getByTestId('saved-places-result')).toHaveText('Picked BERLIN-TEMPELHOF.')
    // the list is in no address
    expect(page.url()).not.toMatch(/saved|places|wd-/)
  })

  test('uses the position of a station of another network and of a town: the closest forecast station is shown, how far it is, and none where none is within 50 km', async ({ page, baseURL }) => {
    await withSaved(page, [hamburgObservation, kiel])
    await backend(page, baseURL!)
    await page.goto('/meteogram')
    // the Forecast opens on the default place, with the picker folded (GH-4877)
    await page.getByTestId('forecast-station-change').click()
    await openMenu(page)
    await page.getByRole('menuitem', { name: /^Hamburg-Fuhlsbüttel/ }).click()
    const summary = page.getByTestId('place-summary')
    await expect(summary).toContainText('Showing HAMBURG-FUHLSBUETTEL (10147), the closest forecast station to Hamburg-Fuhlsbüttel,')
    await expect(summary).toContainText(/\d+(\.\d+)? (m|km) away\./)
    await expect(page).toHaveURL(/station=10147/)

    // a town whose nearest forecast station is farther than 50 km: said, and no forecast shown as its own
    await openMenu(page)
    await page.getByRole('menuitem', { name: /^Kiel/ }).click()
    await expect(summary).toContainText('No forecast station is within 50 km of Kiel.')
    await expect(summary).toContainText('so its forecast is not the forecast of Kiel and none is shown.')
  })
})

test.describe('the climate stripes', () => {
  test('use the position of a town for the nearest station of their own list, and say which it is and how far; none is taken where it is too far', async ({ page, baseURL }) => {
    await withSaved(page, [tuttlingen, badToelz])
    await backend(page, baseURL!)
    await page.goto('/stripes')
    await openMenu(page)
    await page.getByRole('menuitem', { name: /^Tuttlingen/ }).click()
    await expect(page.getByTestId('saved-places-result')).toContainText(/^Nearest station to Tuttlingen: Donaueschingen \(Landeplatz\) \(00011\), \d+(\.\d)? km away\.$/)
    await expect(page.getByTestId('saved-places-problem')).toHaveCount(0)

    await openMenu(page)
    await page.getByRole('menuitem', { name: /^Bad Tölz/ }).click()
    await expect(page.getByTestId('saved-places-problem')).toContainText('No station is within 50 km of Bad Tölz. The nearest,')
    await expect(page.getByTestId('saved-places-problem')).toContainText('so it is not picked.')
  })
})

test.describe('Ask the weather', () => {
  test('takes the place `wd-place` kept over into the list, once, and removes it', async ({ page, baseURL }) => {
    await page.addInitScript(() => {
      try {
        if (!localStorage.getItem('wd-places'))
          localStorage.setItem('wd-place', JSON.stringify({ id: '01975', name: 'Hamburg-Fuhlsbüttel', latitude: 53.6332, longitude: 9.9881, region: 'Hamburg' }))
      }
      catch {}
    })
    await backend(page, baseURL!)
    await page.goto('/')
    await expect(page.getByTestId('place-button')).toContainText('Hamburg-Fuhlsbüttel')
    await page.getByTestId('place-button').click()
    await expect(page.getByRole('dialog').getByRole('option')).toHaveText([/Saved place, Hamburg-Fuhlsbüttel/])
    await page.keyboard.press('Escape')
    expect(await page.evaluate(() => localStorage.getItem('wd-place'))).toBeNull()
    expect((await keptPlaces(page)).map(place => place.name)).toEqual(['Hamburg-Fuhlsbüttel'])
    // and it stays there after a reload
    await page.reload()
    await expect(page.getByTestId('place-button')).toContainText('Hamburg-Fuhlsbüttel')
    expect(await keptPlaces(page)).toHaveLength(1)
  })

  test('is used by the keyboard alone: the place dialog lists the saved places, the default first, and links to "My places"', async ({ page, baseURL }) => {
    await withSaved(page, [hamburgObservation, tuttlingen])
    await backend(page, baseURL!)
    await page.goto('/')
    const place = page.getByTestId('place-button')
    await expect(place).toContainText('Hamburg-Fuhlsbüttel')
    // the list is in the dialog alone: no dropdown beside the place
    await expect(page.getByTestId('saved-places-button')).toHaveCount(0)
    const dialog = page.getByRole('dialog')
    const openDialog = async () => {
      await place.focus()
      await page.keyboard.press('Enter')
      await expect(dialog.getByRole('combobox')).toBeFocused()
    }

    await openDialog()
    await expect(dialog.getByRole('option')).toHaveText([/Saved place, Hamburg-Fuhlsbüttel.*default/, /Saved place, Tuttlingen/])
    await page.keyboard.press('ArrowDown')
    await page.keyboard.press('Enter')
    await expect(dialog).toHaveCount(0)
    await expect(place).toContainText('Tuttlingen')
    await expect(page.getByTestId('place-station-line')).toContainText(/\d+(\.\d+)? (m|km) away\./)

    // the link below the list leads to the page of the list, and the dialog is gone
    await openDialog()
    await dialog.getByTestId('palette-places').focus()
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(/\/places$/)
    await expect(dialog).toHaveCount(0)
    await page.getByRole('button', { name: 'Actions for Tuttlingen' }).click()
    await page.getByRole('menuitem', { name: 'Rename' }).click()
    await page.getByRole('textbox', { name: 'New name for Tuttlingen' }).fill('Work')
    await page.keyboard.press('Enter')
    await expect(page.getByTestId('places-status')).toHaveText('Renamed to Work.')
    expect((await keptPlaces(page)).map(entry => entry.name)).toEqual(['Hamburg-Fuhlsbüttel', 'Work'])
    await page.goto('/')

    // the name given to an entry is the reader's label: shown on the page, never in the link, which carries the town's own name
    await openDialog()
    await dialog.getByRole('option', { name: /Hamburg-Fuhlsbüttel/ }).click()
    await expect(page).toHaveURL(/place=01975/)
    await expect(dialog).toHaveCount(0)
    await openDialog()
    await dialog.getByRole('option', { name: /Work/ }).click()
    await expect(place).toContainText('Work')
    await expect(page).toHaveURL(/placeName=Tuttlingen/)
    expect(page.url()).not.toContain('Work')
  })

  test('the header search finds a saved place before the stations, and leads where the station found by name leads', async ({ page, baseURL }) => {
    await withSaved(page, [hamburgObservation])
    const mock = await backend(page, baseURL!)
    // the map's list has the station: without it the map drops the station of the address once the list is in (GH-5473)
    const stations = mock.handlers.stations!
    mock.handlers.stations = (url, route) => url.searchParams.get('network') === 'observation' && !url.searchParams.has('stations')
      ? { stations: [HAMBURG_CLIMATE] }
      : stations(url, route)
    await page.goto('/glossary')
    await page.keyboard.press('Control+k')
    await page.getByRole('dialog').getByRole('combobox').fill('hamburg')
    const first = page.getByRole('dialog').getByRole('option').first()
    await expect(first).toContainText('Saved place, Hamburg-Fuhlsbüttel')
    await first.click()
    // the station is picked once the map has its list, and the address keeps it
    await expect(page.getByTestId('map-station-name')).toHaveText('Hamburg-Fuhlsbüttel')
    await expect(page).toHaveURL(/\/map\?layer=measured&station=01975/)
  })

  test('the header search opens the map at the point of a saved station whose network the map does not show', async ({ page, baseURL }) => {
    await withSaved(page, [{ id: 'p5', kind: 'station', name: 'Ottawa office', region: null, latitude: 45.3833, longitude: -75.7167, station: { provider: 'eccc', network: 'observation', id: '4337' } }])
    await backend(page, baseURL!)
    await page.goto('/glossary')
    await page.keyboard.press('Control+k')
    await page.getByRole('dialog').getByRole('combobox').fill('ottawa')
    const first = page.getByRole('dialog').getByRole('option').first()
    await expect(first).toContainText('Saved place, Ottawa office')
    await first.click()
    await expect(page).toHaveURL(/\/map\?lat=45\.3833&lon=-75\.7167/)
  })
})

// GH-5330: a tab on a page that does not use the list hears nothing of what another tab saves
test.describe('two tabs', () => {
  const goTo = (page: Page, path: string) => page.evaluate(to => (document.querySelector('#__nuxt') as any).__vue_app__.config.globalProperties.$router.push(to), path)
  const save = async (page: Page) => {
    await page.getByTestId('save-place').click()
    await expect(page.getByTestId('save-place')).toHaveText('Saved')
  }

  test('keeps what the other tab saved while this one was on a page without the list, and shows it', async ({ context, page, baseURL }) => {
    await backend(page, baseURL!)
    // the first tab reads the list, then goes where nothing uses it
    await page.goto('/meteogram?station=10384')
    await expect(page.getByTestId('save-place')).toHaveText('Save place')
    await goTo(page, '/glossary')
    await expect(page).toHaveURL(/glossary/)
    await expect(page.getByTestId('save-place')).toHaveCount(0)

    const other = await context.newPage()
    await backend(other, baseURL!)
    await other.goto('/meteogram?station=10147')
    await save(other)

    await goTo(page, '/meteogram?station=10384')
    await expect(page.getByTestId('saved-places-button')).toHaveText('Saved places (1)')
    await save(page)
    expect((await keptPlaces(page)).map(entry => entry.name)).toHaveLength(2)
    await expect(other.getByTestId('saved-places-button')).toHaveText('Saved places (2)')
  })
})
