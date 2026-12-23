// What the tours of the Query page, the Map and the History (GH-5035) are answered in the tests: the stations of their
// examples, a few days of two years, and a station's history
import type { HistoryResponse, Station, Value } from '../../shared/types/api'

const RUNNING_END = new Date(Date.now() - 2 * 86_400_000).toISOString().replace(/T.*$/, 'T00:00:00+00:00')

export const TOUR_STATIONS: Station[] = [
  { station_id: '01975', name: 'Hamburg-Fuhlsbüttel', region: 'Hamburg', latitude: 53.6332, longitude: 9.9881, elevation: 11, start_timestamp: '1936-01-01T00:00:00+00:00', end_timestamp: RUNNING_END },
  { station_id: '03987', name: 'Potsdam', region: 'Brandenburg', latitude: 52.3812, longitude: 13.0622, elevation: 81, start_timestamp: '1893-01-01T00:00:00+00:00', end_timestamp: RUNNING_END },
]

export const TOUR_QUERY_VALUES: Value[] = TOUR_STATIONS.flatMap(station => [1996, 2024].map((year): Value => ({
  station_id: station.station_id,
  resolution: 'daily',
  dataset: 'climate_summary',
  parameter: 'temperature_air_mean_2m',
  timestamp: `${year}-07-01T00:00:00+00:00`,
  value: year === 1996 ? 7.5 : 11.2,
  quality_flags: '10',
})))

const record = { station_id: '01975', station_name: 'Hamburg-Fuhlsbüttel' }

export const TOUR_HISTORY: HistoryResponse = {
  histories: [{
    station_id: '01975',
    geography: [
      { ...record, station_elevation: 11.7, latitude: 53.638, longitude: 9.9994, valid_from: '1934-08-01T00:00:00+00:00', valid_to: '1995-09-04T00:00:00+00:00' },
      { ...record, station_elevation: 11, latitude: 53.6332, longitude: 9.9881, valid_from: '1995-09-05T00:00:00+00:00', valid_to: null },
    ],
    device: [
      { ...record, device_type: 'Stationsbarometer', device_height: 16.3, latitude: 53.63, longitude: 10, station_elevation: 12, valid_from: '1936-01-01T00:00:00+00:00', valid_to: '1946-10-31T00:00:00+00:00', method: 'Luftdruckmessung, konv.' },
    ],
    missing_data: {
      summary: [{ ...record, parameter: 'TGK', valid_from: '1936-01-01T00:00:00+00:00', valid_to: '2026-04-18T00:00:00+00:00', missing_count: 365, description: 'Gesamt_Messzeitraum' }],
      periods: [{ ...record, parameter: 'TGK', valid_from: '1946-01-01T00:00:00+00:00', valid_to: '1946-12-31T00:00:00+00:00', missing_count: 365, description: '' }],
    },
  }],
}
