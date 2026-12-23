// What the Explorer's tour (GH-5035) is answered in the tests: the station, the coverage and the three days of its example
import type { Station, Value } from '../../shared/types/api'

export const ZINNWALD: Station = {
  station_id: '05779',
  name: 'Zinnwald-Georgenfeld',
  region: 'Sachsen',
  latitude: 50.7313,
  longitude: 13.7516,
  elevation: 877,
  start_timestamp: '1971-01-01T00:00:00+00:00',
  end_timestamp: '2026-01-01T00:00:00+00:00',
}

export const TOUR_COVERAGE = {
  daily: {
    description: null,
    datasets: {
      climate_summary: {
        description: 'Daily station observations (temperature, precipitation, sunshine duration, etc.) for Germany.',
        parameters: [
          { name: 'precipitation_amount', name_original: 'rsk', unit_type: 'precipitation', unit: 'millimeter', description: 'Daily precipitation amount.', aggregation: 'sum' },
        ],
      },
    },
  },
}

export const TOUR_VALUES: Value[] = [['11', 67.9], ['12', 312], ['13', 26.3]].map(([day, value]) => ({
  station_id: '05779',
  resolution: 'daily',
  dataset: 'climate_summary',
  parameter: 'precipitation_amount',
  timestamp: `2002-08-${day}T00:00:00+00:00`,
  value: value as number,
  quality_flags: '10',
}))
