import type { CoastalWater } from './coastal-waters-build'
import type { Box } from './warnings'
import { COASTAL_WATERS } from './coastal-waters-data'
import { outlineContains } from './warnings'

export type { CoastalWater } from './coastal-waters-build'

/**
 * DWD's coastal-water warn areas (GH-4589): the areas of the warnings that have no polygon in the community product (`Ostfriesische Küste`,
 * `Nordfriesische Küste`, `Helgoland`, `Elbe-/Wesermündung`, `Elbe von Hamburg bis Cuxhaven`, `Flensburg bis Fehmarn`, `Östlich Fehmarn bis
 * Rügen`, `Östlich Rügen`; warn cells of type 5). The outlines are DWD's own (`coastal-waters-data.ts`, made from its geoserver layer by
 * `scripts/refresh-coastal-waters.mjs`), with the islands as holes: a place on an island, and a town on the coast, is on land and is no
 * point of the area. A point is in an area if DWD's outline holds it, its edge included, as the backend's own test of a polygon is.
 */

interface Placed extends CoastalWater {
  box: Box
}

const AREAS: readonly Placed[] = COASTAL_WATERS.map((area) => {
  const points = area.outline.flatMap(surface => surface[0] ?? [])
  const latitudes = points.map(point => point[0])
  const longitudes = points.map(point => point[1])
  return { ...area, box: { south: Math.min(...latitudes), north: Math.max(...latitudes), west: Math.min(...longitudes), east: Math.max(...longitudes) } }
})

/** The areas of the coastal waters, by warn cell id */
export const COASTAL_WATER_AREAS: readonly CoastalWater[] = AREAS

/** The coastal-water areas whose outline holds the point, by warn cell id: none for a point on land or on the open sea, one where the areas do not meet */
export function coastalWatersAt(latitude: number, longitude: number): CoastalWater[] {
  return AREAS
    .filter(area => latitude >= area.box.south && latitude <= area.box.north && longitude >= area.box.west && longitude <= area.box.east
      && outlineContains(area.outline, latitude, longitude))
}
