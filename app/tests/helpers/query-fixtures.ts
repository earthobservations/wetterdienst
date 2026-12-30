import type { QueryCatalog, QueryDataset } from '../../app/utils/query-catalog'
import type { Ast, ListedStation } from '../../app/utils/query-planner'
import { refuseQueryStatements, rewriteNames } from '../../app/utils/query-names'
import { vetNames } from '../../app/utils/query-planner'
import { readSql } from '../../app/utils/query-sql'

// What the tests of the Query page's planner (GH-4554) read a query with: the page's own reader (`utils/query-sql.ts`), on the query
// with its names written as the page holds the tables under (`utils/query-names.ts`), which is what the planner is handed.

function dataset(resolution: string, name: string, parameters: string[]): QueryDataset {
  return {
    key: `${resolution}/${name}`,
    resolution,
    dataset: name,
    description: '',
    parameters: parameters.map(parameter => ({ name: parameter, unit: '', description: '' })),
  }
}

// DWD's observations do not require a date (`date_required` of `GET /api/providers` is false): a request with none is answered with
// a station's whole record, which the page never asks for
const OBSERVATION = {
  provider: 'dwd',
  network: 'observation',
  kind: 'observation' as const,
  usable: true,
  dateRequired: false,
}

/** A catalogue of four networks: DWD's observations and forecast, a network that needs a key the server lacks, and one that wants no date */
export const CATALOG: QueryCatalog = {
  'dwd.observation': {
    ...OBSERVATION,
    datasets: [
      dataset('daily', 'climate_summary', ['temperature_air_mean_2m', 'temperature_air_max_2m', 'temperature_air_min_2m', 'precipitation_height', 'sunshine_duration']),
      dataset('hourly', 'temperature_air', ['temperature_air_mean_2m', 'humidity']),
      dataset('10_minutes', 'precipitation', ['precipitation_height']),
      dataset('annual', 'more_precip', ['precipitation_height']),
    ],
  },
  'dwd.mosmix': {
    provider: 'dwd',
    network: 'mosmix',
    kind: 'forecast',
    usable: true,
    dateRequired: false,
    datasets: [dataset('hourly', 'small', ['temperature_air_mean_2m', 'wind_speed'])],
  },
  'aemet.observation': {
    provider: 'aemet',
    network: 'observation',
    kind: 'observation',
    usable: false,
    dateRequired: true,
    datasets: null,
  },
  'noaa.ghcn': {
    provider: 'noaa',
    network: 'ghcn',
    kind: 'observation',
    usable: true,
    dateRequired: true,
    datasets: [dataset('daily', 'data', ['temperature_air_mean_2m', 'precipitation_height'])],
  },
}

/** The tree of a query, which must be readable: what a test hands the planner */
export async function treeOf(sql: string): Promise<Ast> {
  refuseQueryStatements(sql)
  vetNames(readSql(sql))
  return readSql(rewriteNames(sql, CATALOG).sql)
}

function station(station_id: string, name: string, latitude: number, longitude: number, elevation: number, start: string, end: string | null = null, region = 'X'): ListedStation {
  return {
    station_id,
    name,
    region,
    latitude,
    longitude,
    elevation,
    wmo_id: null,
    start_timestamp: start,
    end_timestamp: end,
  }
}

/** The station list of `dwd.observation` as far as these tests read it */
export const DWD_STATIONS: ListedStation[] = [
  station('01975', 'Hamburg-Fuhlsbüttel', 53.6332, 9.9881, 11, '1891-01-01T00:00:00+00:00', null, 'Hamburg'),
  station('03987', 'Potsdam', 52.3813, 13.0622, 81, '1893-01-01T00:00:00+00:00', null, 'Brandenburg'),
  station('00433', 'Berlin-Tempelhof', 52.4676, 13.4021, 48, '1948-01-01T00:00:00+00:00', '2008-05-31T00:00:00+00:00', 'Berlin'),
  station('05792', 'Zugspitze', 47.4209, 10.9847, 2964, '1900-01-01T00:00:00+00:00', null, 'Bayern'),
  station('02564', 'Kiel-Holtenau', 54.3777, 10.1434, 27, '1957-01-01T00:00:00+00:00', null, 'Schleswig-Holstein'),
  station('04411', 'Schleswig', 54.5275, 9.5486, 43, '1950-01-01T00:00:00+00:00', null, 'Schleswig-Holstein'),
]

export const LIMITS = { max_rows: 500_000, max_stations: 100, max_stream_rows: 10_000_000, max_files: 1000 }
export const NOW = Date.UTC(2026, 10, 30)
