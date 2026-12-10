import type { CompletionModel, Suggestions } from '../../app/utils/query-completion'
import { describe, expect, it } from 'vitest'
import { listEntry, suggest, tablesIn, VALUE_VALID_FOR } from '../../app/utils/query-completion'
import { CATALOG, DWD_STATIONS } from '../helpers/query-fixtures'

// What the editor of the Query page offers at the cursor (GH-4554). `|` marks the cursor in the texts.

const model = {
  catalog: {
    ...CATALOG,
    // the datasets of this one are not read yet
    'noaa.ghcn': { ...CATALOG['noaa.ghcn']!, datasets: null },
  },
  stations: (key: string, _datasets: readonly string[]) => key === 'dwd.observation' ? DWD_STATIONS : undefined,
}

function at(marked: string): Suggestions | null {
  const cursor = marked.indexOf('|')
  // the one `|` is the cursor, taken out by its position (a SQL text may hold another, as in `a || b`)
  const text = marked.slice(0, cursor) + marked.slice(cursor + 1)
  return suggest(text, cursor, model)
}

const labels = (suggestions: Suggestions | null) => suggestions?.options.map(option => option.label)

const W = 'wetterdienst'

describe('tables', () => {
  it('after FROM and JOIN: the first word of the names', () => {
    expect(labels(at('SELECT * FROM |'))).toEqual([W])
    expect(labels(at('SELECT * FROM wet|'))).toEqual([W])
    expect(at('SELECT * FROM wet|')!.from).toBe('SELECT * FROM '.length)
    expect(labels(at('select * from a join |'))).toEqual([W])
  })

  it('after the first word: the providers, of the networks that have tables', () => {
    expect(labels(at(`SELECT * FROM ${W}.|`))).toEqual(['dwd', 'aemet', 'noaa'])
    expect(labels(at(`SELECT * FROM ${W}.dw|`))).toEqual(['dwd', 'aemet', 'noaa'])
    expect(at(`SELECT * FROM ${W}.dw|`)!.from).toBe(`SELECT * FROM ${W}.`.length)
    expect(at('SELECT * FROM dwd.|')).toBeNull()
  })

  it('after the provider: its networks, with their kind, and a note on one that needs credentials', () => {
    const networks = at(`SELECT * FROM ${W}.dwd.|`)!
    expect(networks.options.map(option => [option.label, option.detail])).toEqual([['observation', 'observation'], ['mosmix', 'forecast']])
    expect(networks.from).toBe(`SELECT * FROM ${W}.dwd.`.length)
    expect(at(`SELECT * FROM ${W}.aemet.|`)!.options[0]!.info).toBe('needs credentials')
  })

  it('after the network: stations and each resolution once, with how many datasets it has', () => {
    const tables = at(`SELECT * FROM ${W}.dwd.observation.|`)!
    expect(tables.options.map(option => [option.label, option.kind, option.detail])).toEqual([
      ['stations', 'table', 'stations'],
      ['daily', 'resolution', '1'],
      ['hourly', 'resolution', '1'],
      ['10_minutes', 'resolution', '1'],
      ['annual', 'resolution', '1'],
    ])
  })

  it('after the resolution: its datasets, with how many parameters each has', () => {
    const tables = at(`SELECT * FROM ${W}.dwd.observation.daily.|`)!
    expect(tables.options.map(option => [option.label, option.detail])).toEqual([['climate_summary', '5']])
    expect(labels(at(`SELECT * FROM ${W}.dwd.observation.10_minutes.|`))).toEqual(['precipitation'])
    expect(labels(at(`SELECT * FROM ${W}.dwd.observation."daily".cl|`))).toEqual(['climate_summary'])
    expect(at(`SELECT * FROM ${W}.dwd.observation."daily".cl|`)!.from).toBe(`SELECT * FROM ${W}.dwd.observation."daily".`.length)
  })

  it('after the dataset: long, the table of a row for each value', () => {
    const tables = at(`SELECT * FROM ${W}.dwd.observation.daily.climate_summary.|`)!
    expect(tables.options.map(option => option.label)).toEqual(['long'])
    expect(tables.options[0]!.info).toContain('quality flags')
    expect(at(`SELECT * FROM ${W}.dwd.observation.daily.nothing.|`)).toBeNull()
  })

  it('asks for the datasets of a network whose are not read', () => {
    const tables = at(`SELECT * FROM ${W}.noaa.ghcn.|`)!
    expect(labels(tables)).toEqual(['stations'])
    expect(tables.needs.coverage).toEqual(['noaa.ghcn'])
  })

  it('nothing for a network that is none, or after a table', () => {
    expect(at(`SELECT * FROM ${W}.dwd.nothing.|`)).toBeNull()
    expect(at(`SELECT * FROM ${W}.dwd.observation.stations.|`)).toBeNull()
    expect(at(`SELECT * FROM ${W}.dwd.observation.daily.climate_summary.long.|`)).toBeNull()
  })
})

describe('columns', () => {
  const wide = `${W}.dwd.observation.daily.climate_summary`
  const from = `FROM ${wide} v JOIN ${wide}.long l USING (station_id) JOIN ${W}.dwd.observation.stations AS s USING (station_id)`

  it('of a wide table after its alias: what a row is of, then the parameters with their unit', () => {
    const columns = at(`SELECT v.| ${from}`)!
    expect(labels(columns)).toEqual(['station_id', 'resolution', 'dataset', 'timestamp', 'temperature_air_mean_2m', 'temperature_air_max_2m', 'temperature_air_min_2m', 'precipitation_height', 'sunshine_duration'])
    expect(columns.options.find(option => option.label === 'timestamp')).toMatchObject({ kind: 'column', detail: 'TIMESTAMP' })
    expect(columns.options.find(option => option.label === 'precipitation_height')).toMatchObject({ kind: 'parameter' })
    expect(columns.options.some(option => option.label === 'value' || option.label === 'parameter')).toBe(false)
  })

  it('of a long table: the row of a value', () => {
    expect(labels(at(`SELECT l.| ${from}`))).toEqual(['station_id', 'resolution', 'dataset', 'parameter', 'timestamp', 'value', 'quality_flags'])
  })

  it('of the stations', () => {
    expect(labels(at(`SELECT s.na| ${from}`))).toContain('name')
    expect(labels(at(`SELECT s.na| ${from}`))).toContain('wmo_id')
    expect(at(`SELECT x.| ${from}`)).toBeNull()
  })

  it('of the tables of the query, each once, where no alias is typed', () => {
    const columns = labels(at(`SELECT | ${from}`))!
    expect(columns.filter(column => column === 'station_id')).toHaveLength(1)
    expect(columns).toContain('value')
    expect(columns).toContain('precipitation_height')
    expect(columns).toContain('latitude')
  })

  it('of a table that has no alias: the stations by their name, a dataset by its whole name', () => {
    expect(labels(at(`SELECT stations.| FROM ${W}.dwd.observation.stations`))).toContain('elevation')
    expect(labels(at(`SELECT ${wide}.| FROM ${wide}`))).toContain('sunshine_duration')
    expect(labels(at(`SELECT ${wide}.long.| FROM ${wide}.long`))).toContain('quality_flags')
    expect(at(`SELECT climate_summary.| FROM ${wide}`)).toBeNull()
  })

  it('asks for the datasets of a network whose are not read', () => {
    expect(at(`SELECT v.| FROM ${W}.noaa.ghcn.daily.data v`)!.needs.coverage).toEqual(['noaa.ghcn'])
  })
})

describe('parameters', () => {
  const from = `FROM ${W}.dwd.observation.daily.climate_summary.long v`

  it('inside the string of a condition on a long table, with the unit and the words of the glossary', () => {
    const suggestions = at(`SELECT * ${from} WHERE v.parameter = 'temp|`)!
    expect(labels(suggestions)).toContain('temperature_air_mean_2m')
    expect(suggestions.from).toBe(`SELECT * ${from} WHERE v.parameter = '`.length)
  })

  it('after IN, in a list, and after LIKE', () => {
    expect(labels(at(`SELECT * ${from} WHERE parameter IN ('precipitation_height', '|`))).toContain('sunshine_duration')
    expect(labels(at(`SELECT * ${from} WHERE parameter NOT LIKE 'p|`))).toContain('precipitation_height')
  })

  it('of the datasets the query reads, each once', () => {
    const suggestions = at(`SELECT * ${from} JOIN ${W}.dwd.observation.hourly.temperature_air.long h USING (station_id) WHERE parameter = '|`)!
    expect(labels(suggestions)!.filter(label => label === 'temperature_air_mean_2m')).toHaveLength(1)
    expect(labels(suggestions)).toContain('humidity')
  })

  it('none where the query reads no long table: a wide one has no such column, and the stations none', () => {
    expect(labels(at(`SELECT * FROM ${W}.dwd.observation.stations WHERE parameter = '|`))).toEqual([])
    expect(labels(at(`SELECT * FROM ${W}.dwd.observation.daily.climate_summary WHERE parameter = '|`))).toEqual([])
  })
})

describe('stations', () => {
  const from = `FROM ${W}.dwd.observation.stations s`

  it('their names after name =, name IN ( and name LIKE, inside a string, with the id', () => {
    const suggestions = at(`SELECT * ${from} WHERE s.name = 'Pots|`)!
    expect(labels(suggestions)).toContain('Potsdam')
    expect(suggestions.options.find(option => option.label === 'Potsdam')!.detail).toBe('03987')
    expect(labels(at(`SELECT * ${from} WHERE name IN ('Potsdam', '|`))).toContain('Kiel-Holtenau')
    expect(labels(at(`SELECT * ${from} WHERE name ILIKE '|`))).toContain('Zugspitze')
  })

  it('a quote in a name is doubled as SQL wants it', () => {
    const list = [{ station_id: '1', name: 'Val d\'Isère' }]
    const suggestions = suggest(`SELECT * FROM ${W}.dwd.observation.stations WHERE name = '`, `SELECT * FROM ${W}.dwd.observation.stations WHERE name = '`.length, { catalog: CATALOG, stations: () => list })!
    expect(suggestions.options[0]!.insert).toBe('Val d\'\'Isère')
  })

  it('their ids after station_id, with the names, and the regions once', () => {
    const ids = at(`SELECT * ${from} WHERE station_id = '|`)!
    expect(ids.options.find(option => option.label === '03987')!.detail).toBe('Potsdam')
    expect(labels(at(`SELECT * ${from} WHERE region = '|`))).toEqual(['Hamburg', 'Brandenburg', 'Berlin', 'Bayern', 'Schleswig-Holstein'])
  })

  it('ask for the list of a network that is not read', () => {
    // the datasets of the network are not known yet: they are asked for, and the list after them
    const suggestions = at(`SELECT * FROM ${W}.noaa.ghcn.stations WHERE name = '|`)!
    expect(suggestions.options).toEqual([])
    expect(suggestions.needs).toEqual({ coverage: ['noaa.ghcn'], stations: [] })
    const known = suggest(`SELECT * FROM ${W}.noaa.ghcn.stations WHERE name = '`, `SELECT * FROM ${W}.noaa.ghcn.stations WHERE name = '`.length, { catalog: CATALOG, stations: () => undefined })!
    expect(known.needs).toEqual({ coverage: [], stations: [{ network: 'noaa.ghcn', datasets: ['daily/data'] }] })
  })
})

// the lists of the stations follow the datasets the query reads (GH-4702): two datasets of one network with stations that differ
describe('the stations of the datasets the query reads', () => {
  const DAILY = [
    { station_id: '00001', name: 'Alsfeld', region: 'Hessen' },
    { station_id: '00002', name: 'Arnsberg', region: 'Nordrhein-Westfalen' },
  ]
  const TEN_MINUTES = [
    { station_id: '00002', name: 'Arnsberg', region: 'Nordrhein-Westfalen' },
    { station_id: '00003', name: 'Aachen', region: 'Nordrhein-Westfalen' },
  ]
  const HELD: Record<string, typeof DAILY> = { 'daily/climate_summary': DAILY, '10_minutes/precipitation': TEN_MINUTES }
  const asked: string[][] = []
  // a list is in hand for a dataset that is in `held`; the model never hands another dataset's stations
  function over(held: readonly string[]) {
    asked.length = 0
    return {
      catalog: CATALOG,
      stations: (_key: string, datasets: readonly string[]) => {
        asked.push([...datasets])
        const lists = datasets.map(dataset => held.includes(dataset) ? HELD[dataset] : undefined)
        return lists.some(list => !list) ? undefined : [...new Map(lists.flatMap(list => list!).map(station => [station.station_id, station])).values()]
      },
    }
  }
  const names = (text: string, model: ReturnType<typeof over>) => suggest(text, text.length, model)!.options.map(option => option.label)
  const DAILY_TABLE = `${W}.dwd.observation.daily.climate_summary`
  const MINUTES_TABLE = `${W}.dwd.observation.10_minutes.precipitation`
  const BOTH = ['daily/climate_summary', '10_minutes/precipitation']
  // the names are those of a stations table, which a values table has no column of (GH-4714): the query joins it
  const STATIONS_TABLE = `${W}.dwd.observation.stations`
  const joined = (table: string) => `SELECT * FROM ${table} v JOIN ${STATIONS_TABLE} s USING (station_id)`

  it('are those of the dataset the query names, and no other', () => {
    const model = over(BOTH)
    expect(names(`${joined(MINUTES_TABLE)} WHERE s.name = '`, model)).toEqual(['Arnsberg', 'Aachen'])
    expect(asked).toEqual([['10_minutes/precipitation']])
    expect(names(`${joined(DAILY_TABLE)} WHERE s.name = '`, model)).toEqual(['Alsfeld', 'Arnsberg'])
    // a long table names its dataset as a wide one does, and the ids and the regions follow the same list
    expect(names(`SELECT * FROM ${MINUTES_TABLE}.long WHERE station_id = '`, model)).toEqual(['00002', '00003'])
    expect(names(`${joined(MINUTES_TABLE)} WHERE s.region = '`, model)).toEqual(['Nordrhein-Westfalen'])
    expect(names(`${joined(DAILY_TABLE)} WHERE name IN ('Alsfeld', '`, model)).toEqual(['Alsfeld', 'Arnsberg'])
  })

  it('are the union of the lists of the datasets a query reads, a station of two once', () => {
    const model = over(BOTH)
    expect(names(`SELECT * FROM ${DAILY_TABLE} d JOIN ${MINUTES_TABLE}.long m USING (station_id) JOIN ${STATIONS_TABLE} s USING (station_id) WHERE name = '`, model)).toEqual(['Alsfeld', 'Arnsberg', 'Aachen'])
    expect(asked).toEqual([BOTH])
  })

  it('are those of the default dataset where the query reads the stations table alone, as the planner reads it', () => {
    const model = over(BOTH)
    expect(names(`SELECT * FROM ${W}.dwd.observation.stations WHERE name = '`, model)).toEqual(['Alsfeld', 'Arnsberg'])
    expect(asked).toEqual([['daily/climate_summary']])
  })

  it('are those of the dataset a query reads together with the stations table, not the default dataset\'s', () => {
    const model = over(BOTH)
    expect(names(`SELECT * FROM ${MINUTES_TABLE} m JOIN ${W}.dwd.observation.stations s USING (station_id) WHERE s.name = '`, model)).toEqual(['Arnsberg', 'Aachen'])
  })

  it('are asked for, and no name of another dataset offered, where the list of the dataset is not in hand', () => {
    // the daily list is in hand and the 10-minute one is not: the query reads the 10-minute one
    const model = over(['daily/climate_summary'])
    const minutes = `${joined(MINUTES_TABLE)} WHERE name = '`
    const suggestions = suggest(minutes, minutes.length, model)!
    expect(suggestions.options).toEqual([])
    expect(suggestions.needs).toEqual({ coverage: [], stations: [{ network: 'dwd.observation', datasets: ['10_minutes/precipitation'] }] })
    // of two datasets, one is missing: nothing is offered of the other, and both are named for the reader to ask for
    const bothText = `SELECT * FROM ${DAILY_TABLE} d JOIN ${MINUTES_TABLE} m USING (station_id) JOIN ${STATIONS_TABLE} s USING (station_id) WHERE name = '`
    const both = suggest(bothText, bothText.length, model)!
    expect(both.options).toEqual([])
    expect(both.needs.stations).toEqual([{ network: 'dwd.observation', datasets: BOTH }])
  })

  it('are none where a table names no dataset of the network, and nothing is asked for', () => {
    const text = `SELECT * FROM ${W}.dwd.observation.daily.nothing n JOIN ${STATIONS_TABLE} s USING (station_id) WHERE name = '`
    const suggestions = suggest(text, text.length, over(BOTH))!
    expect(suggestions.options).toEqual([])
    expect(suggestions.needs).toEqual({ coverage: [], stations: [] })
  })
})

// the other ids of a station: wmo_id, wigos_id and icao_id (GH-4711)
describe('the ids of the stations', () => {
  const LIST = [
    { station_id: '01975', name: 'Hamburg-Fuhlsbüttel', wmo_id: '10147', wigos_id: '0-20000-0-10147', icao_id: 'EDDH' },
    { station_id: '03987', name: 'Potsdam', wmo_id: '10379', wigos_id: null, icao_id: null },
    // a station whose list fills no id, and one with empty ids
    { station_id: '04411', name: 'Schleswig', wmo_id: null },
    { station_id: '05792', name: 'Zugspitze', wmo_id: '', wigos_id: '', icao_id: '' },
    // two stations that share an id, and an id with a quote in it
    { station_id: '09999', name: 'Hamburg-Nord', wmo_id: '10147', wigos_id: '0-20000-0-10147', icao_id: 'ED\'DH' },
    { station_id: '09998', name: 'Hamburg-Fuhlsbüttel', wmo_id: '10147', icao_id: 'EDDH' },
  ]
  const over = { catalog: CATALOG, stations: () => LIST }
  const from = `FROM ${W}.dwd.observation.stations s`
  const options = (text: string, model: { catalog: typeof CATALOG, stations: CompletionModel['stations'] } = over) => suggest(text, text.length, model)!.options

  it('after each column, inside a string: only the ids a list fills, with the name of the station', () => {
    const wmo = options(`SELECT * ${from} WHERE wmo_id = '`)
    expect(wmo.map(option => option.label)).toEqual(['10147', '10379'])
    expect(wmo.find(option => option.label === '10379')!.detail).toBe('Potsdam')
    expect(wmo[0]!.kind).toBe('station')
    expect(options(`SELECT * ${from} WHERE wigos_id = '`).map(option => option.label)).toEqual(['0-20000-0-10147'])
    expect(options(`SELECT * ${from} WHERE icao_id = '`).map(option => [option.label, option.insert])).toEqual([['EDDH', 'EDDH'], ['ED\'DH', 'ED\'\'DH']])
  })

  it('an id of several stations is once, with each distinct name', () => {
    expect(options(`SELECT * ${from} WHERE wmo_id = '`)[0]!.detail).toBe('Hamburg-Fuhlsbüttel / Hamburg-Nord')
    expect(options(`SELECT * ${from} WHERE icao_id = '`)[0]!.detail).toBe('Hamburg-Fuhlsbüttel')
  })

  it('in every position of a condition, with an alias of the table', () => {
    for (const condition of ['wmo_id =', 's.wmo_id <>', 's.wmo_id !=', 'wmo_id LIKE', 's.wmo_id NOT LIKE', 'wmo_id ILIKE', 'wmo_id NOT ILIKE', 'WMO_ID IN (', 's.wmo_id NOT IN (', 'wmo_id IN (\'10147\', ']) {
      expect(options(`SELECT * ${from} WHERE ${condition} '`).map(option => option.label), condition).toEqual(['10147', '10379'])
    }
    expect(options(`SELECT * ${from} WHERE s.wigos_id IN ('0-20000-0-10147', '`).map(option => option.label)).toEqual(['0-20000-0-10147'])
  })

  it('none where no list fills the id, and the names are not affected', () => {
    const bare = { catalog: CATALOG, stations: () => [{ station_id: '1', name: 'A' }, { station_id: '2', name: 'B', wmo_id: null }] }
    expect(options(`SELECT * ${from} WHERE wmo_id = '`, bare)).toEqual([])
    expect(options(`SELECT * ${from} WHERE icao_id = '`, bare)).toEqual([])
    expect(options(`SELECT * ${from} WHERE name = '`, bare).map(option => option.label)).toEqual(['A', 'B'])
  })

  it('one id of the stations of two networks, once', () => {
    const two = { catalog: CATALOG, stations: (key: string) => key === 'dwd.observation' ? [LIST[0]!] : [{ station_id: 'X', name: 'HAMBURG FUHLSBUETTEL', wmo_id: '10147' }] }
    const offered = options(`SELECT * FROM ${W}.dwd.observation.stations a, ${W}.noaa.ghcn.stations b WHERE wmo_id = '`, two)
    expect(offered.map(option => option.label)).toEqual(['10147'])
    expect(offered[0]!.detail).toBe('Hamburg-Fuhlsbüttel / HAMBURG FUHLSBUETTEL')
  })

  it('follow the lists of the datasets the query reads, and ask for one that is not in hand', () => {
    const inHand = { catalog: CATALOG, stations: (_key: string, datasets: readonly string[]) => datasets.includes('10_minutes/precipitation') ? [LIST[1]!] : undefined }
    const minutes = `SELECT * FROM ${W}.dwd.observation.10_minutes.precipitation p JOIN ${W}.dwd.observation.stations s USING (station_id) WHERE wmo_id = '`
    expect(suggest(minutes, minutes.length, inHand)!.options.map(option => option.label)).toEqual(['10379'])
    const model = { catalog: CATALOG, stations: (_key: string, datasets: readonly string[]) => datasets.includes('10_minutes/precipitation') ? undefined : LIST }
    const text = minutes
    const suggestions = suggest(text, text.length, model)!
    expect(suggestions.options).toEqual([])
    expect(suggestions.needs.stations).toEqual([{ network: 'dwd.observation', datasets: ['10_minutes/precipitation'] }])
  })
})

// where a column's values are offered (GH-4714): a table of the query has the column, written as it is or in double quotes
describe('the values of a column of the stations', () => {
  const LIST = [
    { station_id: '01975', name: 'Hamburg-Fuhlsbüttel', region: 'Hamburg', wmo_id: '10147', wigos_id: '0-20000-0-10147', icao_id: 'EDDH' },
    { station_id: '09999', name: 'Val d\'Isère', region: 'Savoie', wmo_id: '07490', icao_id: 'ED\'DH' },
  ]
  const over = { catalog: CATALOG, stations: () => LIST }
  const options = (text: string) => suggest(text, text.length, over)!.options
  const STATIONS = `${W}.dwd.observation.stations`
  const WIDE_TABLE = `${W}.dwd.observation.daily.climate_summary`

  it('none where the query reads only values tables, which have no such column', () => {
    for (const table of [WIDE_TABLE, `${WIDE_TABLE}.long`]) {
      for (const column of ['name', 'region', 'wmo_id', 'wigos_id', 'icao_id']) {
        expect(options(`SELECT * FROM ${table} WHERE ${column} = '`), `${table} ${column}`).toEqual([])
        expect(options(`SELECT * FROM ${table} w WHERE w.${column} IN ('`), `${table} w.${column}`).toEqual([])
      }
    }
  })

  it('the ids of the stations are offered after station_id for a values table, which has that column', () => {
    expect(options(`SELECT * FROM ${WIDE_TABLE} WHERE station_id = '`).map(option => option.label)).toEqual(['01975', '09999'])
  })

  it('one that is joined to a stations table has them, by the alias of the table', () => {
    const joined = `SELECT * FROM ${WIDE_TABLE} w JOIN ${STATIONS} s USING (station_id)`
    expect(options(`${joined} WHERE name = '`).map(option => option.label)).toEqual(['Hamburg-Fuhlsbüttel', 'Val d\'Isère'])
    expect(options(`${joined} WHERE s.name = '`)).toHaveLength(2)
    // `w` is the values table: it has no `name`, whatever the other table of the query has
    // a table that has an alias is not called by its name
    expect(options(`SELECT * FROM ${WIDE_TABLE} climate_summary JOIN ${STATIONS} s USING (station_id) WHERE climate_summary.name = '`)).toEqual([])
    expect(options(`SELECT * FROM ${W}.dwd.observation.daily.climate_summary stations JOIN ${STATIONS} s USING (station_id) WHERE stations.name = '`)).toEqual([])
    // an alias with a dollar sign is an alias
    expect(options(`SELECT * FROM ${WIDE_TABLE} w$1 JOIN ${STATIONS} s USING (station_id) WHERE w$1.name = '`)).toEqual([])
    // by its own name where it has no alias
    expect(options(`SELECT * FROM ${WIDE_TABLE} JOIN ${STATIONS} s USING (station_id) WHERE climate_summary.name = '`)).toEqual([])
    expect(options(`SELECT * FROM ${WIDE_TABLE} JOIN ${STATIONS} USING (station_id) WHERE stations.name = '`)).toHaveLength(2)
    expect(options(`${joined} WHERE w.name = '`)).toEqual([])
    expect(options(`${joined} WHERE w.station_id = '`)).toHaveLength(2)
  })

  it('a column in double quotes, with or without the alias, gets the same', () => {
    const from = `FROM ${STATIONS} s`
    expect(options(`SELECT * ${from} WHERE s."icao_id" = '`).map(option => option.label)).toEqual(['EDDH', 'ED\'DH'])
    expect(options(`SELECT * ${from} WHERE "icao_id" LIKE '`)).toHaveLength(2)
    expect(options(`SELECT * ${from} WHERE "s"."icao_id" = '`)).toHaveLength(2)
    expect(options(`SELECT * ${from} WHERE s."NAME" IN ('Hamburg-Fuhlsbüttel', '`)).toHaveLength(2)
    expect(options(`SELECT * ${from} WHERE "region" NOT IN ('`).map(option => option.label)).toEqual(['Hamburg', 'Savoie'])
    // a quote that is not the column's own is no column
    expect(at(`SELECT * FROM ${STATIONS} s WHERE "name = '|`)).toBeNull()
    expect(at(`SELECT * FROM ${STATIONS} s WHERE xname = '|`)).toBeNull()
  })

  it('a value with an apostrophe is listed as it is and put in as SQL wants it, and what is typed of it narrows the list', () => {
    const found = options(`SELECT * FROM ${STATIONS} WHERE name = '`).find(option => option.label === 'Val d\'Isère')!
    expect(found.insert).toBe('Val d\'\'Isère')
    // the list matches what is typed against the written form and shows the value
    expect(listEntry(found)).toEqual({ label: 'Val d\'\'Isère', displayLabel: 'Val d\'Isère', apply: 'Val d\'\'Isère' })
    expect(listEntry(options(`SELECT * FROM ${STATIONS} WHERE name = '`)[0]!)).toEqual({ label: 'Hamburg-Fuhlsbüttel', apply: 'Hamburg-Fuhlsbüttel' })
    for (const typed of ['', 'Val', 'Val d', 'Val d\'\'', 'Val d\'\'Is', 'D\'\'Hondt'])
      expect(VALUE_VALID_FOR.test(typed), typed).toBe(true)
    // a lone quote closes the string
    expect(VALUE_VALID_FOR.test('Val d\'')).toBe(false)
    expect(VALUE_VALID_FOR.test('Val d\'\'\'')).toBe(false)
  })
})

describe('where the page offers nothing', () => {
  it('inside a string that is no value of a column it knows', () => {
    expect(at(`SELECT * FROM ${W}.dwd.observation.stations WHERE region = 'Berlin' AND note = 'x|`)).toBeNull()
  })
})

describe('tablesIn', () => {
  it('reads the tables and the aliases, as the text has them so far', () => {
    expect(tablesIn(`SELECT * FROM ${W}.dwd.observation.daily.climate_summary v, ${W}.dwd.mosmix.hourly.small.long AS m JOIN ${W}.dwd.observation.stations USING (station_id) WHERE 1`)).toEqual([
      { network: 'dwd.observation', table: 'daily/climate_summary', shape: 'wide', alias: 'v', parts: [W, 'dwd', 'observation', 'daily', 'climate_summary'] },
      { network: 'dwd.mosmix', table: 'hourly/small', shape: 'long', alias: 'm', parts: [W, 'dwd', 'mosmix', 'hourly', 'small', 'long'] },
      { network: 'dwd.observation', table: 'stations', shape: 'stations', alias: 'stations', parts: [W, 'dwd', 'observation', 'stations'] },
    ])
  })

  it('reads quoted parts, parts with a digit first, any case, and no name of the form before', () => {
    expect(tablesIn(`SELECT * FROM "WetterDienst".DWD."observation".10_minutes."Precipitation"`).map(use => use.table)).toEqual(['10_minutes/precipitation'])
    expect(tablesIn(`SELECT * FROM dwd.observation.stations, dwd.observation."daily/climate_summary" x`)).toEqual([])
  })

  it('takes no keyword for an alias', () => {
    expect(tablesIn(`SELECT * FROM ${W}.dwd.observation.stations WHERE 1`)[0]!.alias).toBe('stations')
    expect(tablesIn(`SELECT * FROM ${W}.dwd.observation.stations LEFT JOIN ${W}.dwd.observation.stations b ON 1`)).toHaveLength(2)
    expect(tablesIn(`SELECT * FROM ${W}.dwd.observation.daily.climate_summary NATURAL JOIN ${W}.dwd.observation.stations`).map(use => use.alias)).toEqual(['', 'stations'])
  })
})
