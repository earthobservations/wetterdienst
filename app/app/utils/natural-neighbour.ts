// Natural neighbour (Sibson) weights of one point among stations in a plane, a port of the backend's `core/natural_neighbour.py` (GH-5191), for the
// pages that work out weights in the browser. The Voronoi cell the point would have among the stations is taken out of theirs: a station's weight
// is the share of the point's cell that was its own before. Pure, and held to weights recorded from the Python function
// (`tests/fixtures/natural-neighbour.json`, which `tests/core/test_natural_neighbour.py` of the backend holds to the function).

export type XY = [number, number]
/** A corner of a convex polygon and the label of the edge that leaves it, -1 for the box the cutting started from */
type Corner = [number, number, number]

/** Stations this close together, or to the point, are in one place (in the unit of the coordinates, metres here) */
const SAME_PLACE = 0.5
/** A point whose widest gap between two directions to stations is within this of a straight angle stands on the edge of the stations' hull */
const ON_EDGE_RADIANS = 1e-6
/** A weight below this is the rounding of an area that is nothing */
const NO_WEIGHT = 1e-9

/** Keep the part of a convex polygon with `a*x + b*y <= c`; the edge the line leaves gets the label */
function cut(polygon: Corner[], a: number, b: number, c: number, label: number): Corner[] {
  const kept: Corner[] = []
  polygon.forEach(([x, y, edge], k) => {
    const [nx, ny] = polygon[(k + 1) % polygon.length]!
    const here = a * x + b * y - c
    const there = a * nx + b * ny - c
    if (here <= 0)
      kept.push([x, y, edge])
    if ((here < 0 && there > 0) || (there < 0 && here > 0)) {
      const t = here / (here - there)
      // leaving the half plane the next edge runs along the line, entering it along the old edge
      kept.push([x + (nx - x) * t, y + (ny - y) * t, here < 0 ? label : edge])
    }
    else if (here === 0 && there > 0) {
      kept[kept.length - 1] = [x, y, label]
    }
  })
  return kept
}

/** The area of a polygon whose corners run anticlockwise */
function area(polygon: Corner[]): number {
  const [x0, y0] = polygon[0] ?? [0, 0]
  let twice = 0
  for (let k = 1; k + 1 < polygon.length; k++) {
    const [ax, ay] = polygon[k]!
    const [bx, by] = polygon[k + 1]!
    twice += (ax - x0) * (by - y0) - (bx - x0) * (ay - y0)
  }
  return twice / 2
}

const sum = (values: Iterable<number>) => [...values].reduce((total, value) => total + value, 0)

/** The weights along the edge of the hull: linear between the nearest station on each side of the point */
function onEdge(directions: { angle: number, place: number }[], distances: number[], before: number, after: number): Map<number, number> {
  const angleOf = new Map(directions.map(({ angle, place }) => [place, angle]))
  const nearestTowards = (corner: number) => directions
    .filter(({ angle }) => {
      const turn = angle - angleOf.get(corner)!
      return Math.abs(turn - 2 * Math.PI * Math.round(turn / (2 * Math.PI))) <= ON_EDGE_RADIANS
    })
    .reduce((best, { place }) => distances[place]! < distances[best]! ? place : best, corner)
  const a = nearestTowards(before)
  const b = nearestTowards(after)
  const total = distances[a]! + distances[b]!
  return new Map([[a, distances[b]! / total], [b, distances[a]! / total]])
}

/** The weights of a point inside the hull, by the areas its cell takes from theirs */
function inside(places: XY[], distances: number[]): Map<number, number> {
  const order = places.map((_, place) => place).sort((a, b) => distances[a]! - distances[b]!)
  // cut out of a small box first, and of a larger one while the cell reaches its sides
  let cell: Corner[] = []
  for (let side = 2 * Math.max(...distances); ; side *= 100) {
    cell = [[-side, -side, -1], [side, -side, -1], [side, side, -1], [-side, side, -1]]
    for (const place of order) {
      // the bisector of a station twice as far as the farthest corner cannot cut the cell
      if (distances[place]! / 2 > Math.max(...cell.map(([x, y]) => Math.hypot(x, y))))
        break
      const [x, y] = places[place]!
      cell = cut(cell, x, y, (x * x + y * y) / 2, place)
    }
    if (cell.every(([, , label]) => label >= 0))
      break
  }
  const neighbours = [...new Set(cell.map(([, , label]) => label))]
  const areas = new Map(neighbours.map((i) => {
    const [xi, yi] = places[i]!
    let part = cell
    for (const j of neighbours) {
      const [xj, yj] = places[j]!
      // nearer to i than to j
      if (i !== j)
        part = cut(part, xj - xi, yj - yi, (xj * xj + yj * yj - xi * xi - yi * yi) / 2, j)
    }
    return [i, area(part)]
  }))
  const total = sum(areas.values())
  const kept = [...areas].filter(([, value]) => value > NO_WEIGHT * total)
  const rest = sum(kept.map(([, value]) => value))
  return new Map(kept.map(([place, value]) => [place, value / rest]))
}

/** The weights of distinct places as seen from the origin */
function ofPlaces(places: XY[]): Map<number, number> | null {
  const distances = places.map(([x, y]) => Math.hypot(x, y))
  const on = places.map((_, place) => place).filter(place => distances[place]! <= SAME_PLACE)
  if (on.length)
    return new Map([[on.reduce((best, place) => distances[place]! < distances[best]! ? place : best), 1]])
  if (places.length < 2)
    return null
  const directions = places.map(([x, y], place) => ({ angle: Math.atan2(y, x), place })).sort((a, b) => a.angle - b.angle)
  let gap = 0
  let before = 0
  let after = 0
  directions.forEach(({ angle, place }, k) => {
    const next = directions[(k + 1) % directions.length]!
    const wide = next.angle + (k + 1 < directions.length ? 0 : 2 * Math.PI) - angle
    if (wide > gap)
      [gap, before, after] = [wide, place, next.place]
  })
  if (gap > Math.PI + ON_EDGE_RADIANS)
    return null
  if (gap >= Math.PI - ON_EDGE_RADIANS)
    return onEdge(directions, distances, before, after)
  return inside(places, distances)
}

/**
 * The weight of each station as seen from `point`, in the order given, 0 for a station that is no natural neighbour; null where the stations
 * do not surround the point. Stations in one place share one weight equally.
 */
export function naturalNeighbourWeights(stations: readonly XY[], point: XY = [0, 0]): number[] | null {
  const places: XY[] = []
  const members: number[][] = []
  // sorted, so that which of two near stations gives the place does not depend on their order
  const shifted = stations.map(([x, y], index) => ({ x: x - point[0], y: y - point[1], index })).sort((a, b) => a.x - b.x || a.y - b.y || a.index - b.index)
  for (const { x, y, index } of shifted) {
    let same = -1
    for (let place = places.length - 1; place >= 0; place--) {
      const [px, py] = places[place]!
      if (x - px > SAME_PLACE)
        break
      if (Math.hypot(x - px, y - py) <= SAME_PLACE)
        same = place
    }
    if (same < 0) {
      places.push([x, y])
      members.push([index])
    }
    else {
      members[same]!.push(index)
    }
  }
  const weights = ofPlaces(places)
  if (!weights)
    return null
  const result = stations.map(() => 0)
  for (const [place, weight] of weights) {
    for (const index of members[place]!)
      result[index] = weight / members[place]!.length
  }
  return result
}
