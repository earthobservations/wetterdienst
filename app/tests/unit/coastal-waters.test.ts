import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { COASTAL_WATER_AREAS, coastalWatersAt } from '../../app/utils/coastal-waters'
import { COASTAL_WATERS_URL, coastalWatersModule, coastalWatersOf } from '../../app/utils/coastal-waters-build'
import { COASTAL_WATERS } from '../../app/utils/coastal-waters-data'

// DWD's coastal-water warn areas (GH-4589): the outlines DWD publishes, shipped as `app/utils/coastal-waters-data.ts` and held here to the answer
// of its geoserver as it was recorded (`tests/fixtures/dwd-warngebiete-kueste.json`, which `scripts/refresh-coastal-waters.mjs` writes with it).

const recorded = JSON.parse(readFileSync(new URL('../fixtures/dwd-warngebiete-kueste.json', import.meta.url), 'utf8')) as { features: Array<{ geometry: { coordinates: unknown }, properties: Record<string, unknown> }> }
const shipped = readFileSync(new URL('../../app/utils/coastal-waters-data.ts', import.meta.url), 'utf8')

/** The eight areas: their warn cells (the ids the warnings carry in `warncell_ids`), DWD's names, and a point in the water of each, found by hand against DWD's own map */
const AREAS = [
  ['501000001', 'Ostfriesische Küste', 53.75, 7.4],
  ['501000002', 'Helgoland', 54.3, 8.0],
  ['501000003', 'Elbe-/Wesermündung', 53.9, 8.65],
  ['501000004', 'Elbe von Hamburg bis Cuxhaven', 53.85, 9.0],
  ['501000005', 'Nordfriesische Küste', 54.7, 8.0],
  ['501000006', 'Flensburg bis Fehmarn', 54.6, 10.4],
  ['501000007', 'Östlich Fehmarn bis Rügen', 54.3, 12.0],
  ['501000008', 'Östlich Rügen', 54.6, 14.0],
] as const

/** Towns on the coast and on its islands (the centres of the towns), which stay on the land rule */
const LAND = [
  ['Cuxhaven', 53.8605, 8.6944],
  ['Norddeich', 53.6247, 7.1608],
  ['Emden', 53.3667, 7.2],
  ['Wilhelmshaven', 53.529, 8.1065],
  ['Bremerhaven', 53.5396, 8.5809],
  ['Husum', 54.4858, 9.0522],
  ['Büsum', 54.1318, 8.8581],
  ['Westerland on Sylt', 54.9079, 8.3036],
  ['Wyk on Föhr', 54.6926, 8.5683],
  ['Norderney', 53.7092, 7.1514],
  ['Borkum', 53.5898, 6.6643],
  ['Langeoog', 53.7233, 7.5],
  ['Spiekeroog', 53.7733, 7.6992],
  ['Wangerooge', 53.7872, 7.91],
  ['Helgoland, the island', 54.1807, 7.8905],
  ['Hamburg', 53.5511, 9.9937],
  ['Glückstadt', 53.7878, 9.4244],
  ['Brunsbüttel', 53.8956, 9.1383],
  ['Stade', 53.6, 9.4764],
  ['Kiel', 54.3233, 10.1394],
  ['Flensburg', 54.7937, 9.4469],
  ['Eckernförde', 54.4737, 9.8366],
  ['Burg on Fehmarn', 54.4412, 11.1932],
  ['Travemünde', 53.9617, 10.8722],
  ['Wismar', 53.8929, 11.4639],
  ['Rostock', 54.0924, 12.0991],
  ['Warnemünde', 54.1767, 12.085],
  ['Stralsund', 54.3096, 13.0821],
  ['Greifswald', 54.0865, 13.3924],
  ['Sassnitz on Rügen', 54.512, 13.642],
] as const

describe('the data of the coastal waters', () => {
  it('is what DWD\'s geoserver served, as it was recorded: the shipped file is built from the recorded answer, byte for byte', () => {
    expect(coastalWatersModule(coastalWatersOf(recorded))).toBe(shipped)
  })

  it('holds the eight areas of the coast, by their warn cells, with DWD\'s names', () => {
    expect(COASTAL_WATERS.map(area => [area.id, area.name])).toEqual(AREAS.map(([id, name]) => [id, name]))
    expect(COASTAL_WATER_AREAS).toHaveLength(8)
    // every one is a warn cell of type 5 in the recorded answer, which is what the warnings without a polygon have
    expect(recorded.features.map(feature => feature.properties.TYPE)).toEqual(Array.from({ length: 8 }).fill(5))
  })

  it('is small and not moved: DWD\'s points at its four decimals, in latitude and longitude, every ring closed', () => {
    expect(shipped.length).toBeLessThan(30_000)
    for (const area of COASTAL_WATERS) {
      expect(area.outline.length).toBeGreaterThan(0)
      for (const surface of area.outline) {
        for (const ring of surface) {
          expect(ring[0]).toEqual(ring.at(-1))
          for (const [latitude, longitude] of ring) {
            expect(latitude).toBeGreaterThan(53)
            expect(latitude).toBeLessThan(55.5)
            expect(longitude).toBeGreaterThan(6)
            expect(longitude).toBeLessThan(14.5)
            expect(Math.abs(latitude * 1e4 - Math.round(latitude * 1e4))).toBeLessThan(1e-6)
          }
        }
      }
    }
    // the first point of the first ring of the first area is DWD's [longitude, latitude] turned round
    const first = (recorded.features.find(feature => feature.properties.WARNCELLID === 501000001)!.geometry.coordinates as number[][][][])[0]![0]![0]!
    expect(COASTAL_WATERS[0]!.outline[0]![0]![0]).toEqual([first[1], first[0]])
  })

  it('has the island of Helgoland as a hole of its area, which is how a point on an island is on land', () => {
    const helgoland = COASTAL_WATERS.find(area => area.id === '501000002')!

    expect(helgoland.outline.some(surface => surface.length > 1)).toBe(true)
  })

  it('is asked of DWD\'s layer of the coastal-water areas, in WGS 84, as GeoJSON', () => {
    expect(COASTAL_WATERS_URL).toContain('typeNames=dwd:Warngebiete_Kueste')
    expect(COASTAL_WATERS_URL).toContain('outputFormat=application/json')
    expect(COASTAL_WATERS_URL).toContain('srsName=EPSG:4326')
  })
})

describe('the builder of the data', () => {
  const feature = (change: (properties: Record<string, unknown>, geometry: Record<string, unknown>) => void = () => {}) => {
    const properties: Record<string, unknown> = { WARNCELLID: 501000009, TYPE: 5, NAME: 'Testwasser' }
    const geometry: Record<string, unknown> = { type: 'Polygon', coordinates: [[[8, 54], [8.1, 54], [8.1, 54.1], [8, 54]]] }
    change(properties, geometry)
    return { type: 'Feature', properties, geometry }
  }
  const collection = (...features: unknown[]) => ({ type: 'FeatureCollection', features })

  it('reads a polygon as one surface, and turns [longitude, latitude] round', () => {
    expect(coastalWatersOf(collection(feature()))).toEqual([{ id: '501000009', name: 'Testwasser', outline: [[[[54, 8], [54, 8.1], [54.1, 8.1], [54, 8]]]] }])
  })

  it.each([
    ['not a collection', { type: 'Feature' }],
    ['an empty collection', collection()],
    ['a warn cell of a commune', collection(feature(properties => (properties.TYPE = 8)))],
    ['a warn cell with no 9-digit id', collection(feature(properties => (properties.WARNCELLID = 5010)))],
    ['a feature with no name', collection(feature(properties => (properties.NAME = '')))],
    ['an area that is no polygon', collection(feature((_properties, geometry) => (geometry.type = 'Point')))],
    ['a ring that is not closed', collection(feature((_properties, geometry) => (geometry.coordinates = [[[8, 54], [8.1, 54], [8.1, 54.1], [8, 54.1]]])))],
    ['a ring of two points', collection(feature((_properties, geometry) => (geometry.coordinates = [[[8, 54], [8, 54]]])))],
    ['a point that is no pair of numbers', collection(feature((_properties, geometry) => (geometry.coordinates = [[[8, 54], ['x', 54], [8.1, 54.1], [8, 54]]])))],
    ['a point far from the coast', collection(feature((_properties, geometry) => (geometry.coordinates = [[[8, 54], [8.1, 54], [8.1, 48], [8, 54]]])))],
    ['two areas of one warn cell', collection(feature(), feature())],
  ])('refuses %s', (_name, answer) => {
    expect(() => coastalWatersOf(answer)).toThrow()
  })
})

describe('coastalWatersAt', () => {
  it.each(AREAS)('finds the area %s (%s) at a point in its water, and no other', (id, name, latitude, longitude) => {
    expect(coastalWatersAt(latitude, longitude).map(area => [area.id, area.name])).toEqual([[id, name]])
  })

  it.each(LAND)('finds no area at %s, a town on land', (_name, latitude, longitude) => {
    expect(coastalWatersAt(latitude, longitude)).toEqual([])
  })

  it.each([
    ['the open German Bight', 54.5, 7.0],
    ['the North Sea off Denmark', 55.5, 5.0],
    ['the Pomeranian Bay', 54.0, 14.3],
    ['the Bay of Kiel, north of the area', 54.9, 10.0],
    ['the middle of Germany', 51.0, 10.0],
    ['Paris', 48.85, 2.35],
  ])('finds no area at %s', (_name, latitude, longitude) => {
    expect(coastalWatersAt(latitude, longitude)).toEqual([])
  })

  it('counts the edge of an outline as inside, as the backend\'s own test of a polygon does: a vertex of every area is in it', () => {
    for (const area of COASTAL_WATERS) {
      const [latitude, longitude] = area.outline[0]![0]![0]!
      expect(coastalWatersAt(latitude, longitude).map(found => found.id), area.name).toContain(area.id)
    }
  })

  it('is outside an island that is a hole of the area: a point in the hole of Helgoland is on land, and the edge of the hole is inside', () => {
    const hole = COASTAL_WATERS.find(area => area.id === '501000002')!.outline.find(surface => surface.length > 1)![1]!
    const latitude = hole.reduce((sum, point) => sum + point[0], 0) / hole.length
    const longitude = hole.reduce((sum, point) => sum + point[1], 0) / hole.length

    expect(coastalWatersAt(latitude, longitude)).toEqual([])
    expect(coastalWatersAt(hole[0]![0], hole[0]![1]).map(area => area.id)).toContain('501000002')
  })

  it('takes a point in two areas where they meet, all of them: the corner at 54 N, 7.925 E is on the edge of the Ostfriesische Küste, of Helgoland and of the Elbe-/Wesermündung', () => {
    expect(coastalWatersAt(54, 7.925).map(area => area.id).sort()).toEqual(['501000001', '501000002', '501000003'])
  })
})
