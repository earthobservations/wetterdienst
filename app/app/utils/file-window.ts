/**
 * How a provider cuts its files, where the range the page would start with can pass the server's `max_files`
 * (GH-5316): `fmi` has a week of hourly data to a file, `lhmt` a day, `eccc` and `metoffice` a calendar year of one
 * station, `aemet` 179 days of daily values, `chmi` a calendar month of one parameter, from 2018, `dmi` a year of
 * hourly values and `nrcs` 366 days of them. A range is read over for every station, so many stations that closed
 * long ago can pass the limit where the rows of their records do not. Not counted here: `knmi`, whose requests hold
 * several stations each, and `geosphere` and `rmi`; a range of theirs that the server refuses is explained on the page.
 */
interface Cut {
  /** the days one file holds, or the calendar unit it is named by */
  per: number | 'month' | 'year'
  /** the days the reader asks for before the first: `dmi` an hour, for the values stamped by their end */
  lead?: number
  /** each parameter is in files of its own */
  perParameter?: boolean
  /** no file is older */
  since?: string
  /** the year nothing is asked for before, for a station the list gives no start (the reader's `_FIRST_YEAR`) */
  firstYear?: number
  /** the parameters the source stopped publishing, and their last year (the reader's `LAST_YEAR`) */
  ended?: Readonly<Record<string, number>>
}

const CHMI_MONTHS: Cut = { per: 'month', perParameter: true, since: '2018-01-01' }
const ECCC_YEARS: Cut = { per: 'year', firstYear: 1840 }

const CUTS: Readonly<Record<string, Cut>> = {
  'aemet/observation/daily': { per: 179, firstYear: 1850 },
  'chmi/observation/10_minutes': CHMI_MONTHS,
  'chmi/observation/hourly': { ...CHMI_MONTHS, ended: { pressure_air_site: 2024 } },
  'dmi/observation/hourly': { per: 365, lead: 1 / 24, firstYear: 1850 },
  'eccc/observation/daily': ECCC_YEARS,
  'eccc/observation/hourly': ECCC_YEARS,
  'eccc/observation/monthly': ECCC_YEARS,
  'fmi/observation/daily': { per: 365, firstYear: 1800 },
  'fmi/observation/hourly': { per: 7, firstYear: 1800 },
  'lhmt/observation/hourly': { per: 1, firstYear: 2014 },
  'metoffice/observation/daily': { per: 'year', firstYear: 1850 },
  'metoffice/observation/hourly': { per: 'year', firstYear: 1850 },
  'nrcs/snotel/hourly': { per: 366, firstYear: 1930 },
}

const DAY = 86_400_000

/** How many years before a station's first date in the list the server still asks for (`_LIST_START_MARGIN_YEARS`) */
const LIST_START_MARGIN_YEARS = 10

/** A station's record, as far as the list says: days as `YYYY-MM-DD` */
export interface FileRecord {
  start?: string | null
  end?: string | null
}

export interface FilesInput {
  provider: string | undefined
  network: string | undefined
  resolution: string | undefined
  /** the records of the stations read, as far as the list has them */
  records: readonly FileRecord[]
  /** the stations read: a point is read from several */
  stationCount: number
  parameterCount: number
  /** their names, where the page has them: one the source no longer publishes has fewer files */
  parameters?: readonly string[]
  /** the server's `max_files`, 0 for none */
  maxFiles: number
  startDate: string
  endDate: string
}

const day = (text: string) => Math.round(Date.parse(text) / DAY)

/** The files of the days from `from` to `to`, both included, as the server counts them */
function filesBetween(cut: Cut, from: number, to: number): number {
  if (from > to)
    return 0
  if (typeof cut.per === 'number')
    return Math.ceil((to - from + 1 + (cut.lead ?? 0)) / cut.per)
  const first = new Date(from * DAY)
  const last = new Date(to * DAY)
  const years = last.getUTCFullYear() - first.getUTCFullYear()
  return cut.per === 'year' ? years + 1 : years * 12 + last.getUTCMonth() - first.getUTCMonth() + 1
}

/** Whether fewer parameters are fewer files: else a file holds them all, and only dates and stations help */
export function filesByParameter(provider: string): boolean {
  return provider === 'chmi' || provider === 'geosphere'
}

const cutOf = (input: FilesInput): Cut | undefined => CUTS[`${input.provider}/${input.network}/${input.resolution}`]

/** The files of all stations, each read from `range` of its record, over the parameters that are in files of their own */
function total(input: FilesInput, cut: Cut, range: (record: FileRecord | undefined) => [number, number]): number {
  const names: readonly (string | undefined)[] = cut.perParameter
    ? Array.from({ length: Math.max(1, input.parameterCount) }, (_, index) => input.parameters?.[index])
    : [undefined]
  const since = cut.since ? day(cut.since) : -Infinity
  let files = 0
  for (const name of names) {
    const lastYear = name === undefined ? undefined : cut.ended?.[name]
    const ended = lastYear === undefined ? Infinity : Date.UTC(lastYear, 11, 31) / DAY
    for (let index = 0; index < Math.max(1, input.stationCount); index++) {
      const [from, to] = range(input.records[index])
      files += filesBetween(cut, Math.max(from, since), Math.min(to, ended))
    }
  }
  return files
}

/**
 * The files of a request with the dates `startDate` to `endDate`, as the server counts them (GH-5316): every station
 * is read over them, one that has closed as well, from some years before its first date in the list, or from the
 * reader's first year where the list has none.
 */
export function filesOfWindow(input: FilesInput): number {
  const cut = cutOf(input)
  if (!cut)
    return 0
  return total(input, cut, (record) => {
    const listed = record?.start ? Number(record.start.slice(0, 4)) - LIST_START_MARGIN_YEARS : cut.firstYear
    const floor = listed === undefined ? -Infinity : Date.UTC(listed, 0, 1) / DAY
    // nothing is asked for past now, 15 hours ahead at most (`_read_window`)
    const ahead = Math.floor((Date.now() + 15 * 3_600_000) / DAY)
    return [Math.max(day(input.startDate), floor), Math.min(day(input.endDate), ahead)]
  })
}

/**
 * The files of a request without dates, which reads each station over its own record (from `startDate` to `endDate`
 * where the list says nothing).
 */
export function filesOfRecords(input: FilesInput): number {
  const cut = cutOf(input)
  if (!cut)
    return 0
  return total(input, cut, record => [day(record?.start ?? input.startDate), day(record?.end ?? input.endDate)])
}

/** Whether a request without dates is within `maxFiles` */
export function recordsWithinFiles(input: FilesInput): boolean {
  return !input.maxFiles || filesOfRecords(input) <= input.maxFiles
}

/** The start the page's own range may have, for its end: `startDate`, or later where its files would pass `maxFiles`. */
export function startWithinFiles(input: FilesInput): string {
  if (!input.maxFiles)
    return input.startDate
  const files = (start: number) => filesOfWindow({ ...input, startDate: new Date(start * DAY).toISOString().slice(0, 10) })
  const first = day(input.startDate)
  if (files(first) <= input.maxFiles)
    return input.startDate
  let tooEarly = first
  let fits = day(input.endDate)
  while (fits - tooEarly > 1) {
    const middle = Math.floor((fits + tooEarly) / 2)
    if (files(middle) <= input.maxFiles)
      fits = middle
    else
      tooEarly = middle
  }
  return new Date(fits * DAY).toISOString().slice(0, 10)
}
