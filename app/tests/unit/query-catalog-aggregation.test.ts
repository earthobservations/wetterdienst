import type { ProviderNetworkCoverageResponse } from '../../shared/types/api'
import { describe, expect, it } from 'vitest'
import { datasetsOf } from '../../app/utils/query-catalog'
import { planChart } from '../../app/utils/query-chart'
import { sumsUp } from '../../app/utils/value-details'

// Which parameters a chart of the Query page draws as bars (GH-4664) is told by the coverage's `aggregation`, which the catalogue keeps
// beside the unit: this holds that it gets there, and that what `sumsUp` calls a sum is what makes the bars.

const coverage = {
  daily: {
    description: null,
    datasets: {
      climate_summary: {
        description: null,
        parameters: [
          { name: 'precipitation_height', name_original: 'rsk', unit_type: 'precipitation', unit: 'millimeter', description: null, aggregation: 'sum', timestamp_position: null },
          { name: 'temperature_air_mean_2m', name_original: 'tmk', unit_type: 'temperature', unit: 'degree_celsius', description: null, aggregation: 'mean', timestamp_position: null },
          { name: 'weather_code', name_original: 'x', unit_type: 'significant_weather', unit: 'dimensionless', description: null, aggregation: null, timestamp_position: null },
        ],
      },
    },
  },
} as unknown as ProviderNetworkCoverageResponse

describe('the aggregation of a parameter in the catalogue', () => {
  const parameters = datasetsOf(coverage)[0]!.parameters

  it('is the coverage\'s, null where the coverage states none', () => {
    expect(parameters.map(parameter => [parameter.name, parameter.aggregation])).toEqual([
      ['precipitation_height', 'sum'],
      ['temperature_air_mean_2m', 'mean'],
      ['weather_code', null],
    ])
  })

  it('makes bars of the parameters that sum and lines of the rest, by the names the page hands the chart', () => {
    const sums = new Set(parameters.filter(parameter => sumsUp(parameter.aggregation)).map(parameter => parameter.name))
    expect([...sums]).toEqual(['precipitation_height'])
    const rows = [{ t: '2020-01-01T00:00:00.000000+00:00', precipitation_height: 1, temperature_air_mean_2m: 2 }]
    const plan = (column: string) => {
      const drawn = planChart({ columns: ['t', column], types: ['time', 'number'], rows, total: 1, sums })
      return drawn.kind === 'line' ? drawn.mark : drawn.kind
    }
    expect(plan('precipitation_height')).toBe('bar')
    expect(plan('temperature_air_mean_2m')).toBe('line')
  })

  it('counts, sums and occurrences add up; a mean, a maximum or none does not', () => {
    expect(['sum', 'count', 'occurrence'].map(sumsUp)).toEqual([true, true, true])
    expect(['mean', 'max', 'min', 'instant', null, undefined].map(sumsUp)).toEqual([false, false, false, false, false, false])
  })
})
