import type { Suggestions } from '../../app/utils/query-completion'
import { describe, expect, it } from 'vitest'
import { suggest, tablesIn } from '../../app/utils/query-completion'
import { CATALOG, DWD_STATIONS } from '../helpers/query-fixtures'

// What the editor of the Query page offers at the cursor (GH-4554). `|` marks the cursor in the texts.

const model = {
  catalog: {
    ...CATALOG,
    // the datasets of this one are not read yet
    'noaa.ghcn': { ...CATALOG['noaa.ghcn']!, datasets: null },
  },
  stations: (key: string) => key === 'dwd.observation' ? DWD_STATIONS : undefined,
}

function at(marked: string): Suggestions | null {
  const cursor = marked.indexOf('|')
  const text = marked.replace('|', '')
  return suggest(text, cursor, model)
}

const labels = (suggestions: Suggestions | null) => suggestions?.options.map(option => option.label)

describe('tables', () => {
  it('after FROM and JOIN: the providers, of the networks that have tables', () => {
    expect(labels(at('SELECT * FROM |'))).toEqual(['dwd', 'aemet', 'noaa'])
    expect(labels(at('SELECT * FROM dw|'))).toEqual(['dwd', 'aemet', 'noaa'])
    expect(at('SELECT * FROM dw|')!.from).toBe('SELECT * FROM '.length)
    expect(labels(at('select * from a join |'))).toEqual(['dwd', 'aemet', 'noaa'])
  })

  it('after the provider: its networks, with their kind, and a note on one that needs credentials', () => {
    const networks = at('SELECT * FROM dwd.|')!
    expect(networks.options.map(option => [option.label, option.detail])).toEqual([['observation', 'observation'], ['mosmix', 'forecast']])
    expect(networks.from).toBe('SELECT * FROM dwd.'.length)
    expect(at('SELECT * FROM aemet.|')!.options[0]!.info).toBe('needs credentials')
  })

  it('after the network: stations and the datasets, quoted where the name needs it', () => {
    const tables = at('SELECT * FROM dwd.observation.|')!
    expect(tables.options.map(option => option.insert)).toEqual(['stations', '"daily/climate_summary"', '"hourly/temperature_air"', '"10_minutes/precipitation"', '"annual/more_precip"'])
    expect(tables.options.map(option => option.label)[1]).toBe('daily/climate_summary')
  })

  it('replaces what is typed of a quoted name, quote and all', () => {
    const tables = at('SELECT * FROM dwd.observation."daily/cl|')!
    expect(tables.from).toBe('SELECT * FROM dwd.observation.'.length)
  })

  it('asks for the datasets of a network whose are not read', () => {
    const tables = at('SELECT * FROM noaa.ghcn.|')!
    expect(labels(tables)).toEqual(['stations'])
    expect(tables.needs.coverage).toEqual(['noaa.ghcn'])
  })

  it('nothing for a network that is none', () => {
    expect(at('SELECT * FROM dwd.nothing.|')).toBeNull()
    expect(at('SELECT * FROM dwd.observation.stations.|')).toBeNull()
  })
})

describe('columns', () => {
  const from = 'FROM dwd.observation."daily/climate_summary" v JOIN dwd.observation.stations AS s USING (station_id)'

  it('of an alias after its dot', () => {
    expect(labels(at(`SELECT v.| ${from}`))).toEqual(['station_id', 'resolution', 'dataset', 'parameter', 'timestamp', 'value', 'quality_flags'])
    expect(labels(at(`SELECT s.na| ${from}`))).toContain('name')
    expect(labels(at(`SELECT s.na| ${from}`))).toContain('wmo_id')
    expect(at(`SELECT x.| ${from}`)).toBeNull()
  })

  it('of the tables of the query, each once, where no alias is typed', () => {
    const columns = labels(at(`SELECT | ${from}`))!
    expect(columns.filter(column => column === 'station_id')).toHaveLength(1)
    expect(columns).toContain('value')
    expect(columns).toContain('latitude')
  })

  it('of a table that has no alias, by its own name', () => {
    expect(labels(at('SELECT stations.| FROM dwd.observation.stations'))).toContain('elevation')
  })
})

describe('parameters', () => {
  const from = 'FROM dwd.observation."daily/climate_summary" v'

  it('inside the string of a condition, with the unit and the words of the glossary', () => {
    const suggestions = at(`SELECT * ${from} WHERE v.parameter = 'temp|`)!
    expect(labels(suggestions)).toContain('temperature_air_mean_2m')
    expect(suggestions.from).toBe(`SELECT * ${from} WHERE v.parameter = '`.length)
  })

  it('after IN, in a list, and after LIKE', () => {
    expect(labels(at(`SELECT * ${from} WHERE parameter IN ('precipitation_height', '|`))).toContain('sunshine_duration')
    expect(labels(at(`SELECT * ${from} WHERE parameter NOT LIKE 'p|`))).toContain('precipitation_height')
  })

  it('of the datasets the query reads, each once', () => {
    const suggestions = at(`SELECT * ${from} JOIN dwd.observation."hourly/temperature_air" h USING (station_id) WHERE parameter = '|`)!
    expect(labels(suggestions)!.filter(label => label === 'temperature_air_mean_2m')).toHaveLength(1)
    expect(labels(suggestions)).toContain('humidity')
  })

  it('none where the query reads no values table', () => {
    expect(labels(at(`SELECT * FROM dwd.observation.stations WHERE parameter = '|`))).toEqual([])
  })
})

describe('stations', () => {
  const from = 'FROM dwd.observation.stations s'

  it('their names after name =, name IN ( and name LIKE, inside a string, with the id', () => {
    const suggestions = at(`SELECT * ${from} WHERE s.name = 'Pots|`)!
    expect(labels(suggestions)).toContain('Potsdam')
    expect(suggestions.options.find(option => option.label === 'Potsdam')!.detail).toBe('03987')
    expect(labels(at(`SELECT * ${from} WHERE name IN ('Potsdam', '|`))).toContain('Kiel-Holtenau')
    expect(labels(at(`SELECT * ${from} WHERE name ILIKE '|`))).toContain('Zugspitze')
  })

  it('a quote in a name is doubled as SQL wants it', () => {
    const list = [{ station_id: '1', name: 'Val d\'Isère' }]
    const suggestions = suggest(`SELECT * FROM dwd.observation.stations WHERE name = '`, `SELECT * FROM dwd.observation.stations WHERE name = '`.length, { catalog: CATALOG, stations: () => list })!
    expect(suggestions.options[0]!.insert).toBe('Val d\'\'Isère')
  })

  it('their ids after station_id, with the names, and the regions once', () => {
    const ids = at(`SELECT * ${from} WHERE station_id = '|`)!
    expect(ids.options.find(option => option.label === '03987')!.detail).toBe('Potsdam')
    expect(labels(at(`SELECT * ${from} WHERE region = '|`))).toEqual(['Hamburg', 'Brandenburg', 'Berlin', 'Bayern', 'Schleswig-Holstein'])
  })

  it('ask for the list of a network that is not read', () => {
    const suggestions = at(`SELECT * FROM noaa.ghcn.stations WHERE name = '|`)!
    expect(suggestions.options).toEqual([])
    expect(suggestions.needs.stations).toEqual(['noaa.ghcn'])
  })
})

describe('where the page offers nothing', () => {
  it('inside a string that is no value of a column it knows', () => {
    expect(at(`SELECT * FROM dwd.observation.stations WHERE region = 'Berlin' AND note = 'x|`)).toBeNull()
  })
})

describe('tablesIn', () => {
  it('reads the tables and the aliases, as the text has them so far', () => {
    expect(tablesIn(`SELECT * FROM dwd.observation."daily/climate_summary" v, dwd.mosmix."hourly/small" AS m JOIN dwd.observation.stations USING (station_id) WHERE 1`)).toEqual([
      { network: 'dwd.observation', table: 'daily/climate_summary', alias: 'v' },
      { network: 'dwd.mosmix', table: 'hourly/small', alias: 'm' },
      { network: 'dwd.observation', table: 'stations', alias: 'stations' },
    ])
  })

  it('takes no keyword for an alias', () => {
    expect(tablesIn('SELECT * FROM dwd.observation.stations WHERE 1')).toEqual([{ network: 'dwd.observation', table: 'stations', alias: 'stations' }])
    expect(tablesIn('SELECT * FROM dwd.observation.stations LEFT JOIN dwd.observation.stations b ON 1')).toHaveLength(2)
  })
})
