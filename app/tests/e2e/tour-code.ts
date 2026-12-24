import type { Page } from '@playwright/test'

/**
 * The requests the page makes for a tour's code, to be read before and after the press of "Show me how". A production build names its chunks by hash and the
 * stylesheets after their component (`ToolTour.<hash>.css`), the dev server asks for the component's file (`ToolTour.vue`): either is told by a name ending in
 * `Tour`, so that the check before the press can fail, and the one after it says the names are still the build's (GH-5060).
 */
export function tourCodeAsked(page: Page): string[] {
  const asked: string[] = []
  page.on('request', (request) => {
    const path = new URL(request.url()).pathname
    if (/\/_nuxt\/(?:.*\/)?\w*Tour(?:\.[\w-]+\.css|\.vue)$/.test(path))
      asked.push(path)
  })
  return asked
}
