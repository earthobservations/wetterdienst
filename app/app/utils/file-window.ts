/**
 * How a provider cuts its files, where the range the page would start with can pass the server's `max_files`
 * (GH-5316): `fmi` has a week of hourly data to a file, `lhmt` a day, `eccc` and `metoffice` a calendar year of one
 * station, `aemet` 179 days of daily values, `chmi` a calendar month of one parameter, from 2018. The other
 * resolutions read file by file stay within it under the rows limit.
 */
interface Cut {
  /** the days one file holds, or the calendar unit it is named by */
  per: number | 'month' | 'year'
  /** each parameter is in files of its own */
  perParameter?: boolean
  /** no file is older */
  since?: string
}

const CHMI_MONTHS: Cut = { per: 'month', perParameter: true, since: '2018-01-01' }

const CUTS: Readonly<Record<string, Cut>> = {
  'aemet/observation/daily': { per: 179 },
  'chmi/observation/10_minutes': CHMI_MONTHS,
  'chmi/observation/hourly': CHMI_MONTHS,
  'eccc/observation/daily': { per: 'year' },
  'eccc/observation/hourly': { per: 'year' },
  'eccc/observation/monthly': { per: 'year' },
  'fmi/observation/daily': { per: 365 },
  'fmi/observation/hourly': { per: 7 },
  'lhmt/observation/hourly': { per: 1 },
  'metoffice/observation/daily': { per: 'year' },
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
    return Math.ceil((to - from + 1) / cut.per)
  const first = new Date(from * DAY)
  const last = new Date(to * DAY)
  const years = last.getUTCFullYear() - first.getUTCFullYear()
  return cut.per === 'year' ? years + 1 : years * 12 + last.getUTCMonth() - first.getUTCMonth() + 1
}

function total(input: FilesInput, cut: Cut, of: (record: FileRecord | undefined) => number): number {
  let files = 0
  for (let index = 0; index < Math.max(1, input.stationCount); index++)
    files += of(input.records[index])
  return files * (cut.perParameter ? Math.max(1, input.parameterCount) : 1)
}

/**
 * Whether a request without dates, which reads each station over its own record (from `startDate` to `endDate` where
 * the list says nothing), is within `maxFiles`.
 */
export function recordsWithinFiles(input: FilesInput): boolean {
  const cut = CUTS[`${input.provider}/${input.network}/${input.resolution}`]
  if (!cut || !input.maxFiles)
    return true
  const since = cut.since ? day(cut.since) : -Infinity
  return total(input, cut, record => filesBetween(
    cut,
    Math.max(since, day(record?.start ?? input.startDate)),
    day(record?.end ?? input.endDate),
  )) <= input.maxFiles
}

/**
 * The start the page's own range may have, for its end: `startDate`, or later where the files of the stations would
 * pass `maxFiles`. A request with dates is read over its window for every station, one that has closed as well, and
 * from some years before the station's first date in the list.
 */
export function startWithinFiles(input: FilesInput): string {
  const cut = CUTS[`${input.provider}/${input.network}/${input.resolution}`]
  if (!cut || !input.maxFiles)
    return input.startDate
  const first = day(input.startDate)
  const last = day(input.endDate)
  const since = cut.since ? day(cut.since) : -Infinity
  const listed = (record: FileRecord | undefined) => record?.start
    ? Date.UTC(Number(record.start.slice(0, 4)) - LIST_START_MARGIN_YEARS, 0, 1) / DAY
    : -Infinity
  const files = (start: number) => total(input, cut, record => filesBetween(cut, Math.max(start, since, listed(record)), last))
  if (files(first) <= input.maxFiles)
    return input.startDate
  let tooEarly = first
  let fits = last
  while (fits - tooEarly > 1) {
    const middle = Math.floor((fits + tooEarly) / 2)
    if (files(middle) <= input.maxFiles)
      fits = middle
    else
      tooEarly = middle
  }
  return new Date(fits * DAY).toISOString().slice(0, 10)
}
