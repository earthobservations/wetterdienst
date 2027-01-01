/**
 * What `/api/statistics` answers the climate page (GH-4791): the months of each year of one station, written as the API writes them. The values are made up,
 * but have the shape of the real ones: counts of days a year for the thresholds, and else a seasonal curve of the temperatures and a little more rain in summer. A precipitation request answers sums, the others
 * means.
 */
import type { StatisticsResponse } from '../../shared/types/api'

const OFFSET: Record<string, number> = { temperature_air_min_2m: -4, temperature_air_mean_2m: 0, temperature_air_max_2m: 4 }

export function climateStatisticsAnswer(query: { stations?: string | null, parameters?: string | null, aggregate?: string | null }, years: [number, number] = [1961, 2025]): StatisticsResponse {
  const station = query.stations ?? ''
  const names = (query.parameters ?? '').split(',').map(parameter => parameter.split('/').at(-1)!)
  const series = names.map((parameter) => {
    const rain = parameter === 'precipitation_amount'
    const groups = []
    if (query.aggregate === 'count') {
      // days past a threshold, a year each: a few more of them year by year
      for (let year = years[0]; year <= years[1]; year++)
        groups.push({ year, count: parameter === 'temperature_air_min_2m' ? 20 + (year % 7) : 10 + (year % 5), searched: 365, expected: 365, complete: true })
      return { station_id: station, resolution: 'daily', dataset: 'climate_summary', parameter, unit: 'unit', unit_symbol: '°C', groups }
    }
    for (let year = years[0]; year <= years[1]; year++) {
      for (let month = 1; month <= 12; month++) {
        const warm = -Math.cos(((month - 0.5) / 12) * 2 * Math.PI)
        const value = rain ? 65 + 15 * warm : 9 + (OFFSET[parameter] ?? 0) + 9 * warm
        groups.push({ year, month, [rain ? 'sum' : 'mean']: Number(value.toFixed(2)), searched: 30, expected: 30, complete: true })
      }
    }
    return { station_id: station, resolution: 'daily', dataset: 'climate_summary', parameter, unit: 'unit', unit_symbol: rain ? 'mm' : '°C', groups }
  })
  return {
    metadata: {
      provider: { attribution: 'Source: Deutscher Wetterdienst', license: { spdx_id: 'CC-BY-4.0', name: 'Creative Commons Attribution 4.0 International', url: 'https://creativecommons.org/licenses/by/4.0/' } },
      warnings: [],
    },
    series,
  } as unknown as StatisticsResponse
}
