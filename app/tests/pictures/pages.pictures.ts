import type { Page } from '@playwright/test'
import { expect, test } from '@playwright/test'
import { recorded, RECORDED_AT, recordedBackend, unpacked } from './recording'
import { eachScreen, rendered, shot, under } from './shots'

// The pictures of the web app's other pages (GH-5032): Overview, Search and settings, Reference pages, Embedding and Run
// your own. The only places shown are public ones: Hamburg, its weather stations and the app's start place, Kiel-Holtenau

const PAGES = recorded('pages')
const ASK = recorded('ask')
const FORECAST = recorded('forecast')

function answers(path: string, query: URLSearchParams) {
  const network = query.get('network')
  if (path === 'stations') {
    if (query.get('name'))
      return FORECAST.station
    return network === 'mosmix' ? FORECAST.station : ASK.station
  }
  if (path === 'values')
    return network === 'mosmix' ? unpacked(FORECAST.values) : unpacked(ASK.values)
  return { '_search/places': PAGES.places, '_search/stations': PAGES.stationSearch, 'glossary': PAGES.glossary, 'providers': PAGES.providers, 'issues': FORECAST.issues, 'version': { version: '0.212.0' } }[path]
}

async function opened(page: Page, baseURL: string, path: string) {
  await page.context().addCookies([{ name: 'wd_lang_pick', value: 'en', url: baseURL }])
  await page.clock.setFixedTime(RECORDED_AT)
  const backend = await recordedBackend(page, baseURL, answers)
  // the search's own routes are the app's server's, not the backend's: answered here, so that it asks nobody
  await page.route('**/_search/**', (route) => {
    const path = new URL(route.request().url()).pathname.slice(1)
    return route.fulfill({ json: answers(path, new URLSearchParams()) })
  })
  await page.goto(path)
  await rendered(page, backend)
  return backend
}

eachScreen(({ theme, screen, viewport }) => {
  const height = screen === 'wide' ? 720 : 704
  const whole = { x: 0, y: 0, width: viewport.width, height }

  // a window of the height of the picture, so that what stands at its foot (a phone's tab bar) is in it
  test.beforeEach(async ({ page }) => page.setViewportSize({ width: viewport.width, height }))

  test('the Overview', async ({ page, baseURL }) => {
    const backend = await opened(page, baseURL!, '/')
    await shot(page, 'index', `result-${screen}-${theme}`, whole)
    expect(backend.unanswered).toEqual([])
  })

  test('Search and settings', async ({ page, baseURL }) => {
    const backend = await opened(page, baseURL!, '/settings')
    if (screen === 'narrow') {
      const units = page.getByRole('heading', { name: 'Units' }).first()
      await under(units, 70)
      await rendered(page, backend)
      await shot(page, 'search-and-settings', `units-${theme}`, { x: 0, y: 60, width: viewport.width, height: 540 })
      await page.evaluate(() => window.scrollTo(0, 0))
    }
    await page.keyboard.press('Control+k')
    const search = page.getByRole('dialog')
    await search.getByRole('combobox').or(search.getByRole('textbox')).first().fill('hamburg')
    await expect(search.getByText('via Photon')).toBeVisible()
    await rendered(page, backend)
    await shot(page, 'search-and-settings', `result-${screen}-${theme}`, whole)
    expect(backend.unanswered).toEqual([])
  })

  test('the Reference pages', async ({ page, baseURL }) => {
    const backend = await opened(page, baseURL!, '/measurement#wind')
    await rendered(page, backend)
    await shot(page, 'reference-pages', `result-${screen}-${theme}`, whole)
    if (screen === 'narrow') {
      await page.goto('/glossary#temperature_air_mean_2m')
      await rendered(page, backend)
      await shot(page, 'reference-pages', `glossary-${theme}`, { x: 0, y: 0, width: viewport.width, height: 600 })
    }
    expect(backend.unanswered).toEqual([])
  })

  test('Embedding', async ({ page, baseURL }) => {
    test.setTimeout(120_000)
    const backend = await opened(page, baseURL!, `/widget?station=10147&theme=${theme}`)
    const content = page.locator('main > div').first()
    await expect(content).toContainText('Yr')
    // as high as what the frame holds, so that nothing is cut off, the credit for the symbols least of all: what stands
    // above and below the main region, and the whole of its content
    const needed = () => page.locator('main').evaluate(main => Math.ceil([...main.parentElement!.children].reduce(
      (sum, child) => sum + (child === main ? main.firstElementChild! : child).getBoundingClientRect().height,
      0,
    )))
    for (let i = 0; i < 3; i++) {
      await page.setViewportSize({ width: viewport.width, height: await needed() })
      await rendered(page, backend)
    }
    expect(page.viewportSize()!.height).toBe(await needed())
    await expect(page.getByTestId('meteogram-credit').or(page.getByTestId('day-symbols-credit')).first()).toBeInViewport({ ratio: 1 })
    await shot(page, 'embedding', `result-${screen}-${theme}`, { x: 0, y: 0, width: viewport.width, height: page.viewportSize()!.height })
    expect(backend.unanswered).toEqual([])
  })

  test('Run your own', async ({ page, baseURL }) => {
    const backend = await opened(page, baseURL!, '/api')
    await shot(page, 'run-your-own', `result-${screen}-${theme}`, whole)
    expect(backend.unanswered).toEqual([])
  })
})
