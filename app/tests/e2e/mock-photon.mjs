// A stand-in for Photon (photon.komoot.io) for the end-to-end tests (GH-3790, GH-3791): the app's server asks it for places
// (`NUXT_PLACES_PHOTON_BASE`, which `playwright.config.ts` points here), so that no automated test ever calls komoot's public server.
//
//   GET /api/?q=&lang=&limit=   GeoJSON as Photon answers, for a few texts; an unsupported `lang` is a 400, as on komoot's server
//   GET /__requests             what was asked, with the headers that came with it: the tests read them to see what the app's server sends
//   DELETE /__requests          forgets them
//   GET /__health               for Playwright's wait
//
// The texts: "bad tölz" and "paris" answer places (real answers, see below), the words of the documentation (`docker`, `statistics`, ...) what the live server answers to them, and "hamburg" the city; "gedrosselt" answers a 429, "kaputt" a 500, "nichts" no hit. Run by hand: `node tests/e2e/mock-photon.mjs 4100`.
import { readFileSync } from 'node:fs'
import { createServer } from 'node:http'
import process from 'node:process'

const port = Number(process.argv[2] || process.env.E2E_PHOTON_PORT || 4100)
/** @type {Array<{ url: string, headers: Record<string, string | string[] | undefined> }>} */
let requests = []

// The answers are real ones of komoot's server, saved (tests/fixtures/photon-badtoelz.json and photon-paris.json: twelve hits each, with the streets, the
// buildings and the boundaries that the app's server leaves out, and the same town as a node, a relation and a boundary); the names of the countries are
// put into the language asked for, as Photon does
const fixture = name => JSON.parse(readFileSync(new URL(`../fixtures/${name}.json`, import.meta.url), 'utf8'))
const COUNTRIES = {
  DE: { en: 'Germany', de: 'Deutschland', fr: 'Allemagne' },
  FR: { en: 'France', de: 'Frankreich', fr: 'France' },
  US: { en: 'United States', de: 'Vereinigte Staaten', fr: 'États-Unis' },
}
function inLanguage(body, lang) {
  for (const hit of body.features) {
    const names = COUNTRIES[hit.properties.countrycode]
    if (names && lang && names[lang])
      hit.properties.country = names[lang]
  }
  return body
}

// What the live Photon answers to words that are no place (GH-3419: the search of the documentation, which people type words into): it answers almost any word
// with something, a street, an office, a shop, a district or a county of that name. The shapes are those of komoot's answers (osm_key, osm_value and
// type; the app's server keeps the settlements, the areas and the like and leaves the rest out), for the words the tests of the search's order type.
function hit(name, osm_key, osm_value, type, extra = {}) {
  return {
    type: 'Feature',
    properties: { osm_type: 'N', osm_id: 1000 + name.length, osm_key, osm_value, type, name, countrycode: 'DE', country: 'Germany', ...extra },
    geometry: { type: 'Point', coordinates: [10, 53.5] },
  }
}
const collection = features => ({ type: 'FeatureCollection', features })
const FUZZY = {
  'interpolate': collection([hit('Interpolate Street', 'highway', 'residential', 'street', { countrycode: 'US', country: 'United States' }), hit('Interrelate', 'shop', 'books', 'house')]),
  'statistics': collection([hit('Statistics', 'office', 'government', 'house'), hit('Statistics', 'building', 'detached', 'house')]),
  'docker': collection([
    hit('Docker', 'boundary', 'administrative', 'district', { osm_type: 'R', osm_id: 1, state: 'Hessen' }),
    hit('Docker', 'boundary', 'administrative', 'district', { osm_type: 'R', osm_id: 2, state: 'Bayern' }),
    hit('Docker River', 'waterway', 'river', 'other', { countrycode: 'AU', country: 'Australia' }),
  ]),
  'mcp': collection([hit('MCP', 'building', 'window_construction', 'house'), hit('McPherson', 'boundary', 'administrative', 'county', { osm_type: 'R', osm_id: 3, state: 'Kansas', countrycode: 'US', country: 'United States' })]),
  'compact': collection([hit('Compact', 'shop', 'convenience', 'house'), hit('Compact', 'office', 'company', 'house')]),
  'station ids': collection([hit('Station IDS', 'amenity', 'fuel', 'house')]),
  'frost days': collection([hit('Frost Days', 'leisure', 'common', 'house'), hit('Frost Days', 'amenity', 'cafe', 'house')]),
  'hamburg': collection([hit('Hamburg', 'place', 'city', 'city', { osm_type: 'R', osm_id: 62782, state: 'Hamburg' })]),
}

const server = createServer((request, response) => {
  const url = new URL(request.url ?? '/', 'http://localhost')
  const json = (status, body) => {
    response.writeHead(status, { 'content-type': 'application/json' })
    response.end(JSON.stringify(body))
  }
  if (url.pathname === '/__health')
    return json(200, { ok: true })
  if (url.pathname === '/__requests') {
    if (request.method === 'DELETE') {
      requests = []
      return json(200, [])
    }
    return json(200, requests)
  }
  if (url.pathname !== '/api/' && url.pathname !== '/api')
    return json(404, { message: 'not found' })
  requests.push({ url: request.url ?? '', headers: { ...request.headers } })
  const lang = url.searchParams.get('lang')
  if (lang && !['default', 'de', 'en', 'fr'].includes(lang))
    return json(400, { lang: [{ message: 'Language is not supported. Supported are: default, de, en, fr', args: {}, value: lang }] })
  const q = (url.searchParams.get('q') ?? '').toLowerCase()
  if (q.startsWith('gedrosselt'))
    return json(429, { message: 'too many requests' })
  if (q.startsWith('kaputt'))
    return json(500, { message: 'broken' })
  if (q.startsWith('bad t'))
    return json(200, inLanguage(fixture('photon-badtoelz'), lang))
  if (q.startsWith('paris'))
    return json(200, inLanguage(fixture('photon-paris'), lang))
  if (FUZZY[q])
    return json(200, inLanguage(FUZZY[q], lang))
  return json(200, { type: 'FeatureCollection', features: [] })
})

server.listen(port, '127.0.0.1')
