import type { DocsNavGroup } from '../../app/utils/docs-navigation'
import { describe, expect, it } from 'vitest'
import { asNavigation, DOCS_NAVIGATION_URL, navigationItems, neighbours, openChain, REST_REFERENCE, SERVER_ROUTES, swaggerDeepLink, walkOrder } from '../../app/utils/docs-navigation'

// The navigation of the documentation (GH-3419): the groups of the toctrees' captions, which of them is open for a page, and the pages
// before and after it in the walk. Swagger UI is a page of the server, not in it.

const GROUPS: DocsNavGroup[] = [
  { caption: 'Get started', children: [{ title: 'Overview', path: '/docs' }, { title: 'Quickstart', path: '/docs/usage/quickstart' }] },
  { caption: 'Reference', children: [{ title: 'REST API', path: '/docs/usage/restapi' }] },
  {
    caption: 'Data',
    children: [
      { title: 'Data', path: '/docs/data', own: true },
      {
        title: 'Providers',
        path: '/docs/data/provider',
        children: [
          { title: 'DWD', path: '/docs/data/provider/dwd', children: [{ title: 'Observation', path: '/docs/data/provider/dwd/observation', children: [{ title: 'daily', path: '/docs/data/provider/dwd/observation/daily' }] }] },
          { title: 'NOAA', path: '/docs/data/provider/noaa', children: [{ title: 'GHCN', path: '/docs/data/provider/noaa/ghcn' }] },
        ],
      },
    ],
  },
]

/** The groups and pages with pages below them that the first rendering shows, indented by depth, each as open or closed; what is closed shows nothing below it */
function opened(items: ReturnType<typeof navigationItems>, depth = 0): string[] {
  return items.flatMap(item => item.children?.length
    ? [`${'  '.repeat(depth)}${item.title}: ${item.defaultOpen ? 'open' : 'closed'}`, ...(item.defaultOpen ? opened(item.children, depth + 1) : [])]
    : [])
}

describe('the group of a page', () => {
  it('is the group that holds it, with the pages above it that have pages below them', () => {
    expect(openChain(GROUPS, '/docs/usage/restapi')).toEqual({ group: 1, ancestors: [] })
    expect(openChain(GROUPS, '/docs/data/provider/dwd/observation/daily')).toEqual({
      group: 2,
      ancestors: ['/docs/data/provider', '/docs/data/provider/dwd', '/docs/data/provider/dwd/observation'],
    })
    expect(openChain(GROUPS, '/docs/data/provider/dwd/observation')).toEqual({ group: 2, ancestors: ['/docs/data/provider', '/docs/data/provider/dwd'] })
  })

  it('is the first group for the home, and none for a path the navigation does not have', () => {
    expect(openChain(GROUPS, '/docs')).toEqual({ group: 0, ancestors: [] })
    expect(openChain(GROUPS, '/docs/nowhere')).toBeNull()
    expect(openChain([], '/docs')).toBeNull()
  })
})

describe('the items of the navigation', () => {
  it('have the captions as their groups, and open on the home "Get started", on a page of Reference that group', () => {
    expect(navigationItems(GROUPS, '/docs').map(item => item.title)).toEqual(['Get started', 'Reference', 'Data'])
    expect(opened(navigationItems(GROUPS, '/docs'))).toEqual(['Get started: open', 'Reference: closed', 'Data: closed'])
    expect(opened(navigationItems(GROUPS, '/docs/usage/restapi'))).toEqual(['Get started: closed', 'Reference: open', 'Data: closed'])
  })

  it('open the chain down to a network page and to a resolution page, and leave the other providers closed', () => {
    const network = ['Get started: closed', 'Reference: closed', 'Data: open', '  Providers: open', '    DWD: open', '      Observation: open', '    NOAA: closed']
    expect(opened(navigationItems(GROUPS, '/docs/data/provider/dwd/observation'))).toEqual(network)
    expect(opened(navigationItems(GROUPS, '/docs/data/provider/dwd/observation/daily'))).toEqual(network)
    expect(opened(navigationItems(GROUPS, '/docs/data/provider/dwd'))).toEqual(
      ['Get started: closed', 'Reference: closed', 'Data: open', '  Providers: open', '    DWD: open', '      Observation: closed', '    NOAA: closed'],
    )
  })

  it('open nothing for a path the navigation does not have', () => {
    expect(opened(navigationItems(GROUPS, '/docs/nowhere'))).toEqual(['Get started: closed', 'Reference: closed', 'Data: closed'])
  })

  it('show a page with pages below it as an item that opens, with the page itself first below it as "Overview", and a page without as a link', () => {
    const providers = navigationItems(GROUPS, '/docs')[2]!.children![1]!
    expect(providers.children!.map(child => child.title)).toEqual(['Overview', 'DWD', 'NOAA'])
    expect(providers.children![0]).toEqual({ 'title': 'Overview', 'path': '/docs/data/provider', 'exact': true, 'aria-label': 'Overview of Providers' })
    expect(navigationItems(GROUPS, '/docs')[0]!.children![1]).toEqual({ title: 'Quickstart', path: '/docs/usage/quickstart', exact: true })
  })

  it('name the own page of a group "Overview", in full for assistive technology, where the file marks it so; the walk keeps its title', () => {
    expect(navigationItems(GROUPS, '/docs')[2]!.children![0]).toEqual({ 'title': 'Overview', 'path': '/docs/data', 'exact': true, 'aria-label': 'Overview of Data' })
    expect(walkOrder(GROUPS).find(page => page.path === '/docs/data')!.title).toBe('Data')
  })
})

describe('the navigation file as the server answered it', () => {
  it('is the groups where it is a list of them', () => {
    expect(asNavigation(GROUPS)).toEqual(GROUPS)
  })

  it('is none where it is HTML (the shell answers a missing file with a 200), a message, nothing, or a list of something else', () => {
    expect(asNavigation('<!DOCTYPE html><html></html>')).toEqual([])
    expect(asNavigation({ statusCode: 404 })).toEqual([])
    expect(asNavigation(null)).toEqual([])
    expect(asNavigation(undefined)).toEqual([])
    expect(asNavigation([1, null, { caption: 3 }, { caption: 'x' }, GROUPS[0]])).toEqual([GROUPS[0]])
  })
})

describe('the previous and next page', () => {
  it('follow the walk: a page, the pages of its toctree, then the next group', () => {
    expect(walkOrder(GROUPS).map(page => page.path)).toEqual([
      '/docs',
      '/docs/usage/quickstart',
      '/docs/usage/restapi',
      '/docs/data',
      '/docs/data/provider',
      '/docs/data/provider/dwd',
      '/docs/data/provider/dwd/observation',
      '/docs/data/provider/dwd/observation/daily',
      '/docs/data/provider/noaa',
      '/docs/data/provider/noaa/ghcn',
    ])
    expect(neighbours(GROUPS, '/docs/usage/restapi')).toEqual([{ title: 'Quickstart', path: '/docs/usage/quickstart' }, { title: 'Data', path: '/docs/data' }])
    expect(neighbours(GROUPS, '/docs/data/provider/dwd/observation/daily')[1]).toEqual({ title: 'NOAA', path: '/docs/data/provider/noaa' })
  })

  it('have none before the home and none after the last page, and none for a path the navigation does not have', () => {
    expect(neighbours(GROUPS, '/docs')[0]).toBeNull()
    expect(neighbours(GROUPS, '/docs/data/provider/noaa/ghcn')[1]).toBeNull()
    expect(neighbours(GROUPS, '/docs/nowhere')).toEqual([null, null])
  })
})

describe('the navigation file and Swagger UI', () => {
  it('is a file of the server, and Swagger UI is not a page of it', () => {
    expect(DOCS_NAVIGATION_URL).toBe('/docs-navigation.json')
    expect(SERVER_ROUTES).toEqual([REST_REFERENCE])
    expect(REST_REFERENCE).toBe('/docs/rest-api/reference')
    expect(walkOrder(GROUPS).map(page => page.path)).not.toContain(REST_REFERENCE)
  })
})

describe('an old link to Swagger UI at /docs', () => {
  it('is the reference with the same hash, for a hash that names an operation', () => {
    expect(swaggerDeepLink('/docs', '#/default/values_api_values_get')).toBe('/docs/rest-api/reference#/default/values_api_values_get')
    expect(swaggerDeepLink('/docs/', '#/')).toBe('/docs/rest-api/reference#/')
  })

  it('is none for an anchor of a page, or for another page', () => {
    for (const [path, hash] of [['/docs', ''], ['/docs', '#features'], ['/docs', '#'], ['/docs/usage/restapi', '#/default/values'], ['/docs/rest-api/reference', '#/default/values']] as const)
      expect(swaggerDeepLink(path, hash), `${path}${hash}`).toBeNull()
  })
})
