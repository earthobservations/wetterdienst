/**
 * How a provider cuts its files, where the range the page would start with can pass the server's `max_files`
 * (GH-5316): `fmi` has a week of hourly data to a file, `lhmt` a day, `eccc` and `metoffice` a year of one station,
 * `aemet` six months of daily values, `chmi` a month of one parameter, from 2018. The other resolutions read file by
 * file stay within it under the rows limit.
 */
interface Cut {
  /** the days one file holds */
  days: number
  /** each parameter is in files of its own */
  perParameter?: boolean
  /** no file is older */
  since?: string
}

const CHMI_MONTHS: Cut = { days: 30, perParameter: true, since: '2018-01-01' }

const CUTS: Readonly<Record<string, Cut>> = {
  'aemet/observation/daily': { days: 179 },
  'chmi/observation/10_minutes': CHMI_MONTHS,
  'chmi/observation/hourly': CHMI_MONTHS,
  'eccc/observation/daily': { days: 365 },
  'eccc/observation/hourly': { days: 365 },
  'eccc/observation/monthly': { days: 365 },
  'fmi/observation/daily': { days: 365 },
  'fmi/observation/hourly': { days: 7 },
  'lhmt/observation/hourly': { days: 1 },
  'metoffice/observation/daily': { days: 365 },
}

const DAY = 86_400_000

/** A station's record, as far as the list says: days as `YYYY-MM-DD` */
export interface FileRecord {
  start?: string | null
  end?: string | null
}

export interface FilesInput {
  provider: string | undefined
  network: string | undefined
  resolution: string | undefined
  /** the records of the stations read; a station without one is counted over the whole window */
  records: readonly FileRecord[]
  /** the stations read: a point is read from several */
  stationCount: number
  parameterCount: number
  /** the server's `max_files`, 0 for none */
  maxFiles: number
  startDate: string
  endDate: string
}

/**
 * The start the page's own range may have, for its end: `startDate`, or later where the files of the stations, each
 * over its own record, would pass `maxFiles`.
 */
export function startWithinFiles(input: FilesInput): string {
  const cut = CUTS[`${input.provider}/${input.network}/${input.resolution}`]
  if (!cut || !input.maxFiles)
    return input.startDate
  const perStation = cut.perParameter ? Math.max(1, input.parameterCount) : 1
  const day = (text: string) => Math.round(Date.parse(text) / DAY)
  const first = day(input.startDate)
  const last = day(input.endDate)
  const since = cut.since ? day(cut.since) : -Infinity
  const files = (start: number) => {
    let total = 0
    for (let index = 0; index < Math.max(1, input.stationCount); index++) {
      const record = input.records[index]
      const from = Math.max(start, since, record?.start ? day(record.start) : -Infinity)
      const to = Math.min(last, record?.end ? day(record.end) : last)
      // a window does not begin where a file does: one more file for each station
      if (from <= to)
        total += (Math.ceil((to - from + 1) / cut.days) + 1) * perStation
    }
    return total
  }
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
