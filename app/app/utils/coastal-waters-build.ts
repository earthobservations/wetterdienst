import type { LatLng } from './storm-cells'

/**
 * DWD's coastal-water warn areas (GH-4589), read from the outlines DWD publishes: what `scripts/refresh-coastal-waters.mjs` runs to make
 * `coastal-waters-data.ts`, and what `tests/unit/coastal-waters.test.ts` runs on the recorded answer to hold that file to it. The script runs
 * this file with Node's own type stripping, so it imports nothing at run time (types only) and uses no syntax that needs a compiler.
 */

/** One coastal-water warn area: its warn cell, DWD's name for it, and its outline (every surface, the edge first and its holes after, `[latitude, longitude]`) */
export interface CoastalWater {
  /** The warn cell id (`WARNCELLID`), which is the id the warnings of the area carry in `warncell_ids` */
  id: string
  /** DWD's German name (`NAME`), which the warnings carry in `area_names` */
  name: string
  outline: LatLng[][][]
}

/**
 * DWD's geoserver layer of the coastal-water warn areas (`Warngebiete_Kueste`), as GeoJSON in WGS 84: the areas of the warnings that have no
 * polygon in the community product. The islands are holes of the areas, so a point on an island is on land.
 */
export const COASTAL_WATERS_URL = 'https://maps.dwd.de/geoserver/dwd/ows?service=WFS&version=2.0.0&request=GetFeature&typeNames=dwd:Warngebiete_Kueste&outputFormat=application/json&srsName=EPSG:4326'

/** The `TYPE` of a warn cell of the coastal waters; the warn cells of the communes are 7 and 8, and a warning of the sea has only cells of type 5 */
export const COASTAL_WATER_CELL_TYPE = 5

/** The box DWD's coastal waters lie in (the north-west to the north-east of Germany's coast); a coordinate outside it is a broken file, not an area */
const LIMITS = { south: 53, north: 55.5, west: 6, east: 14.5 }

const isRecord = (value: unknown): value is Record<string, unknown> => typeof value === 'object' && value !== null && !Array.isArray(value)

function ringOf(ring: unknown, name: string): LatLng[] {
  if (!Array.isArray(ring) || ring.length < 4)
    throw new Error(`${name}: a ring has fewer than 4 points`)
  const points = ring.map((point: unknown): LatLng => {
    if (!Array.isArray(point) || typeof point[0] !== 'number' || typeof point[1] !== 'number' || !Number.isFinite(point[0]) || !Number.isFinite(point[1]))
      throw new TypeError(`${name}: a point is no pair of numbers`)
    const [longitude, latitude] = point as [number, number]
    if (latitude < LIMITS.south || latitude > LIMITS.north || longitude < LIMITS.west || longitude > LIMITS.east)
      throw new Error(`${name}: the point ${latitude}, ${longitude} is outside the coast of Germany`)
    return [latitude, longitude]
  })
  const [first, last] = [points[0]!, points.at(-1)!]
  if (first[0] !== last[0] || first[1] !== last[1])
    throw new Error(`${name}: a ring is not closed`)
  return points
}

/**
 * The coastal-water areas of an answer of DWD's geoserver (GeoJSON), by warn cell id.
 *
 * Nothing is simplified or moved: the points are DWD's, at the four decimals it serves (some 10 m). `[longitude, latitude]` becomes the
 * `[latitude, longitude]` the app's outlines are in.
 *
 * @param collection - The parsed GeoJSON `FeatureCollection`
 * @throws {Error} A file that is not what the layer serves: no area, a feature that is no area of type 5, or a ring that is broken
 */
export function coastalWatersOf(collection: unknown): CoastalWater[] {
  if (!isRecord(collection) || collection.type !== 'FeatureCollection' || !Array.isArray(collection.features) || collection.features.length === 0)
    throw new Error('The answer is no collection of coastal-water areas')
  const areas = collection.features.map((feature: unknown): CoastalWater => {
    const properties = isRecord(feature) && isRecord(feature.properties) ? feature.properties : null
    const geometry = isRecord(feature) && isRecord(feature.geometry) ? feature.geometry : null
    if (!properties || !geometry)
      throw new Error('A feature has no properties or no geometry')
    const id = typeof properties.WARNCELLID === 'number' ? String(properties.WARNCELLID) : ''
    const name = typeof properties.NAME === 'string' ? properties.NAME : ''
    if (!/^\d{9}$/.test(id) || !name)
      throw new Error(`A feature has no warn cell id or no name (${id}, ${name})`)
    if (properties.TYPE !== COASTAL_WATER_CELL_TYPE)
      throw new Error(`${name}: the warn cell is of type ${String(properties.TYPE)}, not ${COASTAL_WATER_CELL_TYPE}`)
    const surfaces = geometry.type === 'MultiPolygon' ? geometry.coordinates : geometry.type === 'Polygon' ? [geometry.coordinates] : null
    if (!Array.isArray(surfaces) || surfaces.length === 0)
      throw new Error(`${name}: the geometry is no polygon`)
    return { id, name, outline: surfaces.map((surface: unknown) => (Array.isArray(surface) ? surface : []).map(ring => ringOf(ring, name))) }
  })
  const ids = areas.map(area => area.id)
  if (new Set(ids).size !== ids.length)
    throw new Error('Two areas have the same warn cell id')
  return areas.toSorted((a, b) => a.id.localeCompare(b.id, 'en'))
}

/**
 * The text of `coastal-waters-data.ts` for the areas: one line to an area, so that a refresh is a diff of the areas that changed. It is a
 * module of its own, `// @generated`, which the linter leaves alone (`eslint.config.mjs`).
 */
export function coastalWatersModule(areas: readonly CoastalWater[]): string {
  return [
    '// @generated by scripts/refresh-coastal-waters.mjs from DWD\'s layer Warngebiete_Kueste: do not edit, run the script (GH-4589)',
    '// Source: https://maps.dwd.de/geoserver/dwd/ows (dwd:Warngebiete_Kueste), (c) Deutscher Wetterdienst, base geometry (c) GeoBasis-DE / BKG 2021 (data modified); terms: CC BY 4.0, https://www.dwd.de/copyright',
    'import type { CoastalWater } from \'./coastal-waters-build\'',
    '',
    'export const COASTAL_WATERS: readonly CoastalWater[] = [',
    ...areas.map(area => `  ${JSON.stringify(area)},`),
    ']',
    '',
  ].join('\n')
}
