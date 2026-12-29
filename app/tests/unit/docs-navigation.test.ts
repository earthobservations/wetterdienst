import type { DocsNavGroup } from '../../app/utils/docs-navigation'
import { describe, expect, it } from 'vitest'
import { asNavigation, DOCS_NAVIGATION_URL, DOCS_SECTIONS, docsCrumbs, docsMenu, docsMenuLabel, neighbours, openChain, REST_REFERENCE, sectionOfPath, sectionsOffered, SERVER_ROUTES, swaggerDeepLink, walkOrder } from '../../app/utils/docs-navigation'

// The navigation of the documentation (GH-3419, GH-5029): the groups of the toctrees' captions, the four parts of the header they make, the
// side menu and the path above the title of a page, and the pages before and after it. Swagger UI is a page of the server, not in it.

const GROUPS: DocsNavGroup[] = [
  { caption: 'Wetterdienst', children: [{ title: 'Wetterdienst', path: '/docs' }] },
  { caption: 'Overview', section: 'Web app', children: [{ title: 'Overview', path: '/docs/web-app' }] },
  { caption: 'Tools', section: 'Web app', children: [{ title: 'Forecast', path: '/docs/web-app/forecast' }, { title: 'Map', path: '/docs/web-app/map' }] },
  { caption: 'Get started', section: 'Library & API', children: [{ title: 'Quickstart', path: '/docs/usage/quickstart' }] },
  { caption: 'Reference', section: 'Library & API', children: [{ title: 'Python API', path: '/docs/usage/python-api' }, { title: 'Library', path: '/docs/library', children: [{ title: 'API', path: '/docs/library/api' }] }] },
  { caption: 'Project', section: 'Library & API', children: [{ title: 'Licence', path: '/docs/license' }] },
  {
    caption: 'Data',
    section: 'Data',
    children: [
      { title: 'Data', path: '/docs/data', own: true },
      { title: 'Parameters', path: '/docs/data/parameters' },
      {
        title: 'Providers',
        path: '/docs/data/provider',
        children: [
          { title: 'Licences', path: '/docs/data/provider/licenses' },
          { title: 'DWD', path: '/docs/data/provider/dwd', children: [{ title: 'Observation', path: '/docs/data/provider/dwd/observation', children: [{ title: 'daily', path: '/docs/data/provider/dwd/observation/daily' }] }, { title: 'Radar', path: '/docs/data/provider/dwd/radar' }] },
          { title: 'NOAA', path: '/docs/data/provider/noaa', children: [{ title: 'GHCN', path: '/docs/data/provider/noaa/ghcn', children: [{ title: 'hourly', path: '/docs/data/provider/noaa/ghcn/hourly' }] }] },
        ],
      },
    ],
  },
]

/** The menu as lines: a heading, its links indented, the pages below a link indented further */
function lines(path: string): string[] {
  return docsMenu(GROUPS, path).flatMap(group => [
    ...(group.heading ? [group.heading] : []),
    ...group.items.flatMap(item => [`  ${item.title}`, ...(item.children ?? []).map(child => `    ${child.title}`)]),
  ])
}

describe('the group of a page', () => {
  it('is the group that holds it, with the pages above it', () => {
    expect(openChain(GROUPS, '/docs/usage/python-api')).toEqual({ group: 4, ancestors: [] })
    expect(openChain(GROUPS, '/docs/data/provider/dwd/observation/daily')).toEqual({
      group: 6,
      ancestors: ['/docs/data/provider', '/docs/data/provider/dwd', '/docs/data/provider/dwd/observation'],
    })
  })

  it('is the first group for the home, and none for a path the navigation does not have', () => {
    expect(openChain(GROUPS, '/docs')).toEqual({ group: 0, ancestors: [] })
    expect(openChain(GROUPS, '/docs/nowhere')).toBeNull()
    expect(openChain([], '/docs')).toBeNull()
  })
})

describe('the part of the header a page is in', () => {
  it('is Web app and Data for their sections, API reference for the group "Reference", Guides for the rest, none for the home', () => {
    const part = (path: string) => sectionOfPath(GROUPS, path)?.label ?? null
    expect(part('/docs/web-app/map')).toBe('Web app')
    expect(part('/docs/data/provider/dwd/observation/daily')).toBe('Data')
    expect(part('/docs/library/api')).toBe('API reference')
    expect(part('/docs/usage/quickstart')).toBe('Guides')
    expect(part('/docs/license')).toBe('Guides')
    expect(part('/docs')).toBeNull()
    expect(part('/docs/nowhere')).toBeNull()
  })
})

describe('the parts the header offers', () => {
  it('are those whose first page the navigation has, and all four where there is no navigation', () => {
    expect(sectionsOffered(GROUPS).map(section => section.key)).toEqual(['guides', 'data', 'api', 'web-app'])
    // a build without `docs/` has the home alone
    const home: DocsNavGroup[] = [{ caption: 'Documentation', children: [{ title: 'Documentation', path: '/docs' }] }]
    expect(sectionsOffered(home)).toEqual([])
    expect(docsMenu(home, '/docs')).toEqual([])
    expect(sectionsOffered([])).toHaveLength(4)
  })

  it('name the side menu', () => {
    expect(docsMenuLabel(GROUPS, '/docs/data/provider/dwd')).toBe('Data pages')
    expect(docsMenuLabel(GROUPS, '/docs')).toBe('Sections')
  })
})

describe('the side menu', () => {
  it('lists the parts on the home, and nothing for a path the navigation does not have', () => {
    expect(docsMenu(GROUPS, '/docs')).toEqual([{ items: DOCS_SECTIONS.map(section => ({ title: section.label, path: section.to })) }])
    expect(docsMenu(GROUPS, '/docs/nowhere')).toEqual([])
    expect(docsMenu([], '/docs')).toEqual([])
  })

  it('lists only the part of the page, a group of one page of its own name as that page\'s link', () => {
    expect(lines('/docs/web-app/map')).toEqual(['  Overview', 'Tools', '  Forecast', '  Map'])
    expect(docsMenu(GROUPS, '/docs/web-app/map')[0]!.items[0]).toEqual({ title: 'Overview', path: '/docs/web-app', name: 'Overview of the web app' })
    expect(lines('/docs/license')).toEqual(['Get started', '  Quickstart', 'Project', '  Licence'])
  })

  it('shows the pages below a page only while the reader is on it or below it', () => {
    expect(lines('/docs/usage/python-api')).toEqual(['Reference', '  Python API', '  Library'])
    expect(lines('/docs/library')).toEqual(['Reference', '  Python API', '  Library', '    API'])
    expect(lines('/docs/library/api')).toEqual(lines('/docs/library'))
  })

  it('lists the providers, and on a page of one changes to it: its networks, the current one\'s pages, then the others', () => {
    const own = ['Data', '  Overview', '  Parameters', '  Licences']
    for (const path of ['/docs/data', '/docs/data/provider', '/docs/data/provider/licenses'])
      expect(lines(path), path).toEqual([...own, 'Providers', '  Overview', '  DWD', '  NOAA'])
    const others = ['Other providers', '  All providers', '  NOAA']
    expect(lines('/docs/data/provider/dwd')).toEqual([...own, 'DWD', '  Overview', '  Observation', '  Radar', ...others])
    expect(lines('/docs/data/provider/dwd/observation')).toEqual([...own, 'DWD', '  Overview', '  Observation', '    daily', '  Radar', ...others])
    expect(lines('/docs/data/provider/dwd/observation/daily')).toEqual(lines('/docs/data/provider/dwd/observation'))
  })

  it('says of what an "Overview" is', () => {
    const names = docsMenu(GROUPS, '/docs/data/provider/dwd').flatMap(group => group.items.map(item => item.name).filter(Boolean))
    expect(names).toEqual(['Overview of Data', 'Overview of DWD'])
  })
})

describe('the path above the title', () => {
  const path = (at: string) => docsCrumbs(GROUPS, at).map(crumb => `${crumb.title} ${crumb.path}`)

  it('is the part of the documentation and the pages above the page', () => {
    expect(path('/docs/data/provider/dwd/observation')).toEqual(['Data /docs/data', 'Providers /docs/data/provider', 'DWD /docs/data/provider/dwd'])
    expect(path('/docs/library/api')).toEqual(['API reference /docs/usage/python-api', 'Library /docs/library'])
    expect(path('/docs/web-app/map')).toEqual(['Web app /docs/web-app'])
  })

  it('is none on the home, on the first page of a part and on an unknown path', () => {
    for (const at of ['/docs', '/docs/data', '/docs/usage/quickstart', '/docs/web-app', '/docs/usage/python-api', '/docs/nowhere'])
      expect(path(at), at).toEqual([])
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
  it('follow one part of the header after another: Guides, Data, API reference, Web app', () => {
    const after = (path: string) => neighbours(GROUPS, path)[1]?.path ?? null
    expect(after('/docs')).toBe('/docs/usage/quickstart')
    expect(after('/docs/usage/quickstart')).toBe('/docs/license')
    expect(after('/docs/license')).toBe('/docs/data')
    expect(after('/docs/data/provider/noaa/ghcn/hourly')).toBe('/docs/usage/python-api')
    expect(after('/docs/library/api')).toBe('/docs/web-app')
    expect(after('/docs/web-app/map')).toBeNull()
    expect(neighbours(GROUPS, '/docs')[0]).toBeNull()
    expect(neighbours(GROUPS, '/docs/nowhere')).toEqual([null, null])
  })

  it('do not lead back into another part of the header, whose last page would be named by its own title alone', () => {
    const before = (path: string) => neighbours(GROUPS, path)[0]?.path ?? null
    expect(before('/docs/usage/python-api')).toBeNull()
    expect(before('/docs/data')).toBeNull()
    expect(before('/docs/web-app')).toBeNull()
    expect(before('/docs/library')).toBe('/docs/usage/python-api')
    // the home is in no part, and has a title of its own
    expect(before('/docs/usage/quickstart')).toBe('/docs')
  })

  it('name the network of a resolution page, whose own title is the same under every network', () => {
    expect(neighbours(GROUPS, '/docs/data/provider/dwd/observation')[1]).toEqual({ title: 'Observation, daily', path: '/docs/data/provider/dwd/observation/daily' })
    expect(neighbours(GROUPS, '/docs/data/provider/noaa')[1]!.title).toBe('GHCN')
    expect(neighbours(GROUPS, '/docs/data/provider/noaa/ghcn')[1]!.title).toBe('GHCN, hourly')
    // the menu and the path above the title have the page's own title
    expect(walkOrder(GROUPS).find(page => page.path === '/docs/data/provider/noaa/ghcn/hourly')!.title).toBe('hourly')
  })

  it('name the overview of a part of what: the walk says "Overview of the web app"', () => {
    const walk = walkOrder(GROUPS)
    expect(walk.find(page => page.path === '/docs/web-app')!.title).toBe('Overview of the web app')
    expect(neighbours(GROUPS, '/docs/web-app/forecast')[0]).toEqual({ title: 'Overview of the web app', path: '/docs/web-app' })
    expect(walk.find(page => page.path === '/docs/data')!.title).toBe('Data')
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
