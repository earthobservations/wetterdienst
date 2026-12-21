import type { Provider } from '../../shared/types/api'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { DOCS_PAGES, docsPageOfProvider, explorerAddress, explorerForDocsPath, isNetworkPage } from '../../app/utils/docs-links'

// Where the documentation and the app point at each other (GH-3419): the button on the page of a network, and the page of the
// documentation each page of the app links to.

function provider(id: string, networks: Array<[string, string] | [string, string, boolean, boolean]>): Provider {
  return { provider: id, networks: networks.map(([network, kind, auth = false, configured = true]) => ({ network, kind, auth, configured })) } as unknown as Provider
}

const PROVIDERS = [
  provider('dwd', [['observation', 'observation'], ['mosmix', 'forecast'], ['derived', 'derived'], ['radar', 'radar'], ['alerts', 'alerts'], ['storm_cells', 'storm_cells'], ['kostra', 'kostra']]),
  provider('noaa', [['ghcn', 'observation']]),
  // a key that is configured, and one that is not
  provider('aemet', [['observation', 'observation', true, true]]),
  provider('metoffice', [['observation', 'observation', true, false]]),
]

describe('the explorer of a page of the documentation', () => {
  it.each([
    ['/docs/data/provider/dwd/observation', '/explorer?provider=dwd&network=observation'],
    ['/docs/data/provider/dwd/mosmix', '/explorer?provider=dwd&network=mosmix'],
    ['/docs/data/provider/dwd/derived', '/explorer?provider=dwd&network=derived'],
    ['/docs/data/provider/noaa/ghcn', '/explorer?provider=noaa&network=ghcn'],
    ['/docs/data/provider/aemet/observation', '/explorer?provider=aemet&network=observation'],
    // a trailing slash is the same page
    ['/docs/data/provider/noaa/ghcn/', '/explorer?provider=noaa&network=ghcn'],
  ])('is %s -> %s', (path, expected) => {
    expect(explorerForDocsPath(path, PROVIDERS)).toBe(expected)
  })

  it.each([
    // the page of a provider is not one network
    '/docs/data/provider/dwd',
    '/docs/data/provider',
    '/docs/data/provider/licenses',
    '/docs/data/provider/data-use',
    // a page below a network (its resolutions, its tables) is not the network's page
    '/docs/data/provider/dwd/observation/daily',
    '/docs/data/provider/dwd/mosmix/elements',
    // a network the explorer has no stations for
    '/docs/data/provider/dwd/radar',
    '/docs/data/provider/dwd/alerts',
    '/docs/data/provider/dwd/storm_cells',
    '/docs/data/provider/dwd/kostra',
    // a network that needs a key the instance has not configured: the explorer does not offer it either
    '/docs/data/provider/metoffice/observation',
    // a provider or a network that the app does not have
    '/docs/data/provider/unknown/observation',
    '/docs/data/provider/dwd/unknown',
    // other pages of the documentation
    '/docs',
    '/docs/usage/restapi',
    '/docs/data/parameters',
    '/data/provider/dwd/observation',
    '/docs/library/data/provider/dwd/observation',
  ])('is none for %s', (path) => {
    expect(explorerForDocsPath(path, PROVIDERS)).toBeNull()
  })

  it('is none until the app has its list of providers, and with none', () => {
    expect(explorerForDocsPath('/docs/data/provider/dwd/observation', undefined)).toBeNull()
    expect(explorerForDocsPath('/docs/data/provider/dwd/observation', [])).toBeNull()
  })

  it('names the provider and the network the way the explorer reads them', () => {
    expect(explorerAddress('dwd', 'observation')).toBe('/explorer?provider=dwd&network=observation')
    expect(explorerAddress('a b', 'c&d')).toBe('/explorer?provider=a%20b&network=c%26d')
  })
})

describe('the pages of networks', () => {
  it('are those below a provider, one level down', () => {
    expect(isNetworkPage('/docs/data/provider/dwd/observation')).toBe(true)
    expect(isNetworkPage('/docs/data/provider/dwd/observation/')).toBe(true)
    for (const path of ['/docs', '/docs/usage/restapi', '/docs/data/provider', '/docs/data/provider/dwd', '/docs/data/provider/dwd/observation/daily'])
      expect(isNetworkPage(path), path).toBe(false)
  })
})

describe('the pages of the documentation that the app links to', () => {
  // the documentation is `docs/`, whose pages the app converts to `/docs/<path without .md>`: a link to a page that is not there is a 404
  const file = (route: string) => join(__dirname, '..', '..', '..', 'docs', `${route.replace(/^\/docs\//, '')}.md`)

  it('are pages of docs/', () => {
    for (const link of Object.values(DOCS_PAGES)) {
      const [route = '', anchor] = link.split('#')
      const source = readFileSync(file(route === '/docs/data/provider' ? '/docs/data/provider/index' : route), 'utf8')
      expect(source.length, route).toBeGreaterThan(0)
      // an anchor is a heading of the page: `What is in it` is `what-is-in-it`
      if (anchor)
        expect(source.split('\n').some(line => /^#{1,6} /.test(line) && line.replace(/^#+ /, '').toLowerCase().replace(/\W+/g, '-') === anchor), link).toBe(true)
    }
  })

  it('has a page of its own for every provider of the app', () => {
    for (const id of ['dwd', 'noaa', 'eccc', 'ea', 'nws', 'geosphere', 'imgw', 'wsv', 'eaufrance', 'meteofrance', 'meteoswiss', 'metno', 'smhi', 'fmi', 'knmi', 'dmi', 'chmi', 'rmi', 'aemet', 'ipma', 'lhmt', 'metoffice', 'nrcs', 'hungaromet']) {
      const route = docsPageOfProvider(id)
      expect(route).toBe(`/docs/data/provider/${id}`)
      expect(readFileSync(file(`${route}/index`), 'utf8').length, route).toBeGreaterThan(0)
    }
  })
})
