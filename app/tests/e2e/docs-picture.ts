import type { Page } from '@playwright/test'

/**
 * The picture of the documentation's home is the live climate stripes of a station of DWD (`/stripes.svg?station=02290&start_year=1781`), which the app's
 * server draws from the backend and so from DWD: the page's `load` waits for it, and with DWD slow a `goto` of `/docs` runs out of the test's time (GH-5306).
 * A test that is about the documentation answers it here with a picture of its own. Call it after `mockBackend`, whose routes would pass the request on:
 * of two routes, the one set up last is asked first.
 *
 * @param page The page that will open the documentation
 */
export async function stubDocsPicture(page: Page): Promise<void> {
  await page.route('**/stripes.svg?station=02290&start_year=1781', route => route.fulfill({
    contentType: 'image/svg+xml',
    body: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 200" width="800" height="200"><rect width="800" height="200" fill="#b2182b"/></svg>',
  }))
}
