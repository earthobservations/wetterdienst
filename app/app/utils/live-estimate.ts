// The live example of interpolation and summary on the documentation's pages (GH-5175): what it asks the REST API, how the answer is read,
// and the one thing it works out itself, the triangle of an interpolation. Pure, and with no import of the app, so that the script that records the
// example's answers (`scripts/record-live-estimate.mjs`) asks with the same requests.

export type LiveMode = 'interpolation' | 'summary'

export const LIVE_PARAMETERS = ['temperature_air_mean_2m', 'precipitation_amount', 'pressure_air_site_mean'] as const
export type LiveParameter = typeof LIVE_PARAMETERS[number]

export const PARAMETER_LABELS: Record<LiveParameter, string> = {
  temperature_air_mean_2m: 'Daily mean air temperature',
  precipitation_amount: 'Daily precipitation',
  pressure_air_site_mean: 'Daily mean station pressure',
}

/** The dataset of DWD's observations the three parameters are of */
export const LIVE_DATASET = 'daily/climate_summary'

/** The longest window, in days: daily values, and an example is no export */
export const MAX_DAYS = 31

/** How many stations a summary shows around the point */
export const SUMMARY_STATIONS = 5

/** The heights a point may be given, in metres, as the REST API takes them for pressure */
export const HEIGHT_RANGE = [-500, 9000] as const

export interface LiveRequest {
  mode: LiveMode
  parameter: LiveParameter
  latitude: number
  longitude: number
  /** The height of the point in metres, or null for none */
  elevation: number | null
  /** `YYYY-MM-DD` */
  start: string
  end: string
}

export interface LiveStation {
  id: string
  name: string
  latitude: number
  longitude: number
  elevation: number | null
  /** km from the point */
  distance: number
}

export interface LiveEstimate {
  date: string
  value: number | null
  /** The ids of the stations the value was made of: up to four for an interpolation, one for a summary */
  taken: string[]
}

export interface LiveData {
  estimates: LiveEstimate[]
  stations: LiveStation[]
  /** The readings of each station, by day */
  readings: Record<string, Record<string, number | null>>
  unit: string
  attribution: string
  license: { name: string, url: string } | null
  processingNote: string
  /** What the backend says about an answer that is not all there */
  warnings: string[]
}

/** The parts of an estimate's answer (`/api/interpolate`, `/api/summarize` with `with_metadata` and `with_stations`) that are read */
export interface EstimateAnswer {
  metadata?: {
    provider?: { attribution?: string | null, license?: { name: string, url: string } | null }
    processing_note?: string
    parameters?: { unit_symbol?: string | null }[]
    warnings?: { message?: string }[]
  }
  stations?: StationRow[]
  values: { timestamp: string, value: number | null, taken_station_id?: string | null, taken_station_ids?: string[] | null }[]
}

export interface StationRow {
  station_id: string
  name: string
  latitude: number
  longitude: number
  elevation: number | null
  distance?: number | null
}

export interface ValuesAnswer {
  stations?: StationRow[]
  values: { station_id: string, timestamp: string, value: number | null }[]
}

/** The query both requests share */
function baseQuery(request: LiveRequest): Record<string, string> {
  return {
    provider: 'dwd',
    network: 'observation',
    parameters: `${LIVE_DATASET}/${request.parameter}`,
    timestamp: `${request.start}/${request.end}`,
  }
}

/** The request of the estimate, as `GET /api/interpolate` or `/api/summarize` take it */
export function estimateRequest(request: LiveRequest): { path: string, query: Record<string, string> } {
  return {
    path: request.mode === 'interpolation' ? '/api/interpolate' : '/api/summarize',
    query: {
      ...baseQuery(request),
      latitude: String(request.latitude),
      longitude: String(request.longitude),
      ...(request.elevation === null ? {} : { elevation: String(request.elevation) }),
      with_metadata: 'true',
      with_stations: 'true',
    },
  }
}

/**
 * The request of the stations' own readings, `GET /api/values`: of the stations an interpolation took (`ids`), or for a summary, whose answer names
 * only the stations it took, of the nearest ones to the point.
 */
export function valuesRequest(request: LiveRequest, ids: readonly string[]): { path: string, query: Record<string, string> } {
  return {
    path: '/api/values',
    query: {
      ...baseQuery(request),
      ...(request.mode === 'interpolation'
        ? { stations: ids.join(',') }
        : { latitude: String(request.latitude), longitude: String(request.longitude), rank: String(SUMMARY_STATIONS) }),
      with_stations: 'true',
    },
  }
}

export function takenIds(answer: EstimateAnswer): string[] {
  return [...new Set(answer.values.flatMap(row => row.taken_station_ids ?? (row.taken_station_id ? [row.taken_station_id] : [])))]
}

const dayOf = (timestamp: string) => timestamp.slice(0, 10)

/** The answer of the estimate and of the values, as the example draws them. `values` is null where no station was to be asked for */
export function liveData(estimate: EstimateAnswer, values: ValuesAnswer | null): LiveData {
  const estimates = estimate.values.map(row => ({
    date: dayOf(row.timestamp),
    value: row.value,
    taken: row.value === null ? [] : row.taken_station_ids ?? (row.taken_station_id ? [row.taken_station_id] : []),
  }))
  // one row for each station, whatever the dataset rows say: the estimate's own first, as it names the distances of the stations it took
  const stations = new Map<string, LiveStation>()
  for (const row of [...(estimate.stations ?? []), ...(values?.stations ?? [])]) {
    if (!stations.has(row.station_id) && typeof row.distance === 'number')
      stations.set(row.station_id, { id: row.station_id, name: row.name, latitude: row.latitude, longitude: row.longitude, elevation: row.elevation, distance: row.distance })
  }
  const readings: LiveData['readings'] = {}
  for (const row of values?.values ?? []) {
    const station = (readings[row.station_id] ??= {})
    station[dayOf(row.timestamp)] = row.value
  }
  const provider = estimate.metadata?.provider
  return {
    estimates,
    stations: [...stations.values()].sort((a, b) => a.distance - b.distance),
    readings,
    unit: estimate.metadata?.parameters?.[0]?.unit_symbol ?? '',
    attribution: provider?.attribution ?? '',
    license: provider?.license ?? null,
    processingNote: estimate.metadata?.processing_note ?? '',
    warnings: (estimate.metadata?.warnings ?? []).map(warning => warning.message ?? '').filter(Boolean),
  }
}

// -------------------------------------------------------------------------------------------- what the reader types

export interface LiveForm {
  latitude: string
  longitude: string
  elevation: string
  start: string
  end: string
}

// a decimal comma too: a phone set to German, French or Italian offers no point on its decimal keypad
const numberOf = (text: string | number) => String(text).trim() === '' ? Number.NaN : Number(String(text).replace(',', '.'))

const DAY_MS = 86_400_000

/** A day as milliseconds, or NaN where the text is no day */
function dayMs(text: string): number {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(text))
    return Number.NaN
  const ms = Date.parse(`${text}T00:00:00Z`)
  // a day the calendar has not (30 February) rolls over, and is then another text
  return Number.isNaN(ms) || new Date(ms).toISOString().slice(0, 10) !== text ? Number.NaN : ms
}

/** The request the boxes name, or why they name none */
export function readForm(form: LiveForm, mode: LiveMode, parameter: LiveParameter): { request: LiveRequest } | { error: string } {
  const latitude = numberOf(form.latitude)
  const longitude = numberOf(form.longitude)
  if (!(latitude >= -80 && latitude <= 84))
    return { error: 'The latitude is a number from -80 to 84.' }
  if (!(longitude >= -180 && longitude <= 180))
    return { error: 'The longitude is a number from -180 to 180.' }
  let elevation: number | null = null
  if (parameter !== 'precipitation_amount' && String(form.elevation).trim() !== '') {
    // "1,200" and "1.200" are each as likely twelve hundred as one point two, so they are refused rather than guessed
    elevation = /^\s*-?[1-9][.,]\d{3}\s*$/.test(String(form.elevation)) ? Number.NaN : numberOf(form.elevation)
    if (!(elevation >= HEIGHT_RANGE[0] && elevation <= HEIGHT_RANGE[1]))
      return { error: `The height is a number of metres from ${HEIGHT_RANGE[0]} to ${HEIGHT_RANGE[1]}, written without a thousands separator.` }
  }
  if (parameter === 'pressure_air_site_mean' && elevation === null)
    return { error: 'Station pressure needs the height of the point, in metres.' }
  const start = dayMs(form.start)
  const end = dayMs(form.end)
  if (Number.isNaN(start) || Number.isNaN(end))
    return { error: 'Give the first and the last day.' }
  if (end < start)
    return { error: 'The last day is before the first.' }
  if ((end - start) / DAY_MS + 1 > MAX_DAYS)
    return { error: `This example takes at most ${MAX_DAYS} days. The Explorer takes more.` }
  return { request: { mode, parameter, latitude, longitude, elevation, start: form.start, end: form.end } }
}

export function formOf(request: LiveRequest): LiveForm {
  return {
    latitude: String(request.latitude),
    longitude: String(request.longitude),
    elevation: request.elevation === null ? '' : String(request.elevation),
    start: request.start,
    end: request.end,
  }
}

/** The address of the same request in the Explorer (`ExplorerTool.vue`'s query) */
export function liveExplorerAddress(request: LiveRequest): string {
  const [resolution, dataset] = LIVE_DATASET.split('/') as [string, string]
  const query = new URLSearchParams({
    provider: 'dwd',
    network: 'observation',
    resolution,
    dataset,
    parameters: request.parameter,
    mode: request.mode,
    interpolationSource: 'manual',
    lat: String(request.latitude),
    lon: String(request.longitude),
    ...(request.elevation === null ? {} : { elevation: String(request.elevation) }),
    startDate: request.start,
    endDate: request.end,
  })
  return `/explorer?${query}`
}

// -------------------------------------------------------------------------------------------- the triangle of an interpolation

/** A point of UTM in metres: the backend's projection (`utm.from_latlon`), in the zone of `zone` for every station, as the backend places them */
export function toUtm(latitude: number, longitude: number, zone: number): [number, number] {
  const k0 = 0.9996
  const e = 0.00669438
  const e2 = e * e
  const e3 = e2 * e
  const ep2 = e / (1 - e)
  const r = 6378137
  const phi = latitude * Math.PI / 180
  const centre = ((zone - 1) * 6 - 180 + 3) * Math.PI / 180
  const sin = Math.sin(phi)
  const cos = Math.cos(phi)
  const tan = sin / cos
  const t = tan * tan
  const n = r / Math.sqrt(1 - e * sin * sin)
  const c = ep2 * cos * cos
  const a = cos * (((longitude * Math.PI / 180 - centre + 3 * Math.PI) % (2 * Math.PI)) - Math.PI)
  const a2 = a * a
  const a3 = a2 * a
  const a4 = a3 * a
  const a5 = a4 * a
  const a6 = a5 * a
  const m = r * ((1 - e / 4 - 3 * e2 / 64 - 5 * e3 / 256) * phi
    - (3 * e / 8 + 3 * e2 / 32 + 45 * e3 / 1024) * Math.sin(2 * phi)
    + (15 * e2 / 256 + 45 * e3 / 1024) * Math.sin(4 * phi)
    - (35 * e3 / 3072) * Math.sin(6 * phi))
  const easting = k0 * n * (a + a3 / 6 * (1 - t + c) + a5 / 120 * (5 - 18 * t + t * t + 72 * c - 58 * ep2)) + 500000
  let northing = k0 * (m + n * tan * (a2 / 2 + a4 / 24 * (5 - t + 9 * c + 4 * c * c) + a6 / 720 * (61 - 58 * t + t * t + 600 * c - 330 * ep2)))
  if (latitude < 0)
    northing += 10000000
  return [easting, northing]
}

/** The zone `utm.from_latlon` picks, with the two exceptions it knows */
export function utmZone(latitude: number, longitude: number): number {
  if (latitude >= 56 && latitude < 64 && longitude >= 3 && longitude < 12)
    return 32
  if (latitude >= 72 && latitude <= 84 && longitude >= 0) {
    if (longitude < 9)
      return 31
    if (longitude < 21)
      return 33
    if (longitude < 33)
      return 35
    if (longitude < 42)
      return 37
  }
  return Math.min(60, Math.floor((((longitude + 180) % 360) + 360) % 360 / 6) + 1)
}

export interface Triangle {
  /** The three stations whose readings are weighted, and each one's share (their sum is 1) */
  corners: { id: string, weight: number }[]
  /** The station of the four that has no share */
  others: string[]
}

type XY = [number, number]

/** The barycentric shares of `p` in the triangle, or null where the triangle has no area */
function shares(p: XY, [a, b, c]: [XY, XY, XY]): [number, number, number] | null {
  const det = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
  if (Math.abs(det) < 1)
    return null
  const u = ((b[1] - c[1]) * (p[0] - c[0]) + (c[0] - b[0]) * (p[1] - c[1])) / det
  const v = ((c[1] - a[1]) * (p[0] - c[0]) + (a[0] - c[0]) * (p[1] - c[1])) / det
  return [u, v, 1 - u - v]
}

/** How far `d` is outside the circle through `a`, `b`, `c`, as a share of its radius: below 0 inside */
function outsideCircle(d: XY, [a, b, c]: [XY, XY, XY]): number {
  const bx = b[0] - a[0]
  const by = b[1] - a[1]
  const cx = c[0] - a[0]
  const cy = c[1] - a[1]
  const det = 2 * (bx * cy - by * cx)
  const x = (cy * (bx * bx + by * by) - by * (cx * cx + cy * cy)) / det
  const y = (bx * (cx * cx + cy * cy) - cx * (bx * bx + by * by)) / det
  const radius = Math.hypot(x, y)
  return (Math.hypot(d[0] - a[0] - x, d[1] - a[1] - y) - radius) / radius
}

/**
 * The triangle of the Delaunay triangulation of four stations that the point lies in, as the backend's interpolation takes it
 * (`_interpolate_group` of `core/interpolate.py`: a triangulation in UTM, and the three corners of the triangle that holds the point, weighted
 * linearly). Null where it is not certain which the backend took: stations nearly on one circle, or a point on no triangle.
 */
export function triangleOf(point: { latitude: number, longitude: number }, stations: readonly { id: string, latitude: number, longitude: number }[]): Triangle | null {
  if (stations.length !== 4)
    return null
  const zone = utmZone(point.latitude, point.longitude)
  const p = toUtm(point.latitude, point.longitude, zone)
  const xy = stations.map(station => toUtm(station.latitude, station.longitude, zone))
  const found: Triangle[] = []
  for (let left = 0; left < 4; left++) {
    const picked = [0, 1, 2, 3].filter(index => index !== left)
    const corners = picked.map(index => xy[index]!) as [XY, XY, XY]
    const weights = shares(p, corners)
    if (!weights)
      continue
    const outside = outsideCircle(xy[left]!, corners)
    // nearly on the circle: the two diagonals of the four are both as good, and which one Qhull takes is not ours to say
    if (Math.abs(outside) < 1e-4)
      return null
    if (outside < 0 || weights.some(weight => weight < -1e-9))
      continue
    found.push({ corners: picked.map((index, at) => ({ id: stations[index]!.id, weight: Math.max(0, weights[at]!) })), others: [stations[left]!.id] })
  }
  // a point on an edge lies in two triangles, with the same two shares and none for the third
  return found.length >= 1 ? found[0]! : null
}

// -------------------------------------------------------------------------------------------- words

/** A value as the example writes it, one decimal, with its unit; "no value" where there is none */
export function valueText(value: number | null | undefined, unit: string): string {
  return value === null || value === undefined ? 'no value' : `${(Math.round(value * 10) / 10 || 0).toFixed(1)} ${unit}`.trim()
}

export const distanceText = (km: number) => `${km.toFixed(1)} km`

export const heightText = (metres: number | null) => metres === null ? 'not given' : `${Math.round(metres)} m`

/** `2022-01-05` as "5 Jan 2022" */
export function dayText(date: string): string {
  return new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' }).format(new Date(`${date}T00:00:00Z`))
}

// -------------------------------------------------------------------------------------------- what a chosen day shows

export interface TableRow {
  station: LiveStation
  /** The station's place among the stations of the answer, nearest first, which its mark is drawn by */
  slot: number
  value: number | null
  /** Of an interpolation the station's weight, of a summary whether it was taken */
  role: string
  /** The station has a part in the value of the day */
  used: boolean
}

export interface DayView {
  date: string
  estimate: number | null
  rows: TableRow[]
  /** The ids of the stations the estimate of the day was made of */
  taken: string[]
  /** The triangle of an interpolation, where it is certain which the backend took */
  triangle: Triangle | null
}

export function dayView(data: LiveData, request: LiveRequest, date: string): DayView {
  const estimate = data.estimates.find(row => row.date === date)
  const taken = estimate?.taken ?? []
  const takenStations = taken.map(id => data.stations.find(station => station.id === id)).filter(station => station !== undefined)
  const triangle = request.mode === 'interpolation' ? triangleOf(request, takenStations) : null
  const rows = data.stations.map((station, slot): TableRow => {
    const used = taken.includes(station.id)
    let role = used ? 'taken' : 'not taken'
    if (request.mode === 'interpolation') {
      // the station's weight in the value of the day
      const corner = triangle?.corners.find(c => c.id === station.id)
      if (!taken.length)
        role = 'none'
      else if (!used)
        role = '0 %'
      else if (taken.length === 1)
        role = '100 %'
      else if (corner)
        role = `${Math.round(corner.weight * 100)} %`
      else role = triangle ? '0 %' : 'unknown'
    }
    // the fourth station of an interpolation is named with the three of the triangle, and has no part
    const part = used && !(triangle && !triangle.corners.some(c => c.id === station.id))
    return { station, slot, value: data.readings[station.id]?.[date] ?? null, role, used: part }
  })
  return { date, estimate: estimate?.value ?? null, rows, taken, triangle }
}

/** The day shown first: of a summary the first on which another station is taken than on the first day, else the first */
export function firstDayOf(data: LiveData, request: LiveRequest): string {
  const first = data.estimates[0]
  if (!first)
    return request.start
  if (request.mode === 'summary') {
    // a day with no value took no station, which is no other station
    const taken = data.estimates.filter(row => row.taken[0])
    const changed = taken.find(row => row.taken[0] !== taken[0]!.taken[0])
    if (changed)
      return changed.date
  }
  return first.date
}

/** The table of a day as text, as the documentation's pages hold it for GitHub and the served Markdown */
export function tableMarkdown(data: LiveData, request: LiveRequest, date: string): string {
  const view = dayView(data, request, date)
  const [column, total] = request.mode === 'interpolation' ? ['Weight', 'Estimate'] : ['In the summary', 'Summary']
  const lines = [
    `| Station | Distance | Height | ${dayText(date)} | ${column} |`,
    '| --- | --- | --- | --- | --- |',
    ...view.rows.map(row => `| ${row.station.name} | ${distanceText(row.station.distance)} | ${heightText(row.station.elevation)} | ${valueText(row.value, data.unit)} | ${row.role} |`),
    `| **${total}** | | | **${valueText(view.estimate, data.unit)}** | |`,
  ]
  return lines.join('\n')
}

/**
 * A station's readings as the chart's points. A summary's are bare lines (`symbolSize` 0 on the series), and a reading with no reading either side
 * makes no line at all, so it keeps a mark: the only one of a one-day window, or one between two gaps.
 */
export function readingPoints(values: (number | null)[]): (number | null | { value: number, symbolSize: number })[] {
  return values.map((value, at) => value !== null && (values[at - 1] ?? null) === null && (values[at + 1] ?? null) === null
    ? { value, symbolSize: 7 }
    : value)
}
