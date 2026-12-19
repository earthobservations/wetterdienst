import type { ProviderNetworkCoverageResponse } from '#shared/types/api'

/**
 * What `/api/coverage` answers (GH-4890): the `metadata` block beside the `resolutions`, which are what the app reads.
 * The block is cut to the members the app could one day read, as the stations' is where a test serves no more.
 */
export function coverageAnswer<T extends ProviderNetworkCoverageResponse>(resolutions: T) {
  return {
    metadata: { api_version: '1', schema_version: '1', warnings: [] as unknown[] },
    resolutions,
  }
}

/**
 * What `/api/glossary` answers (GH-4890): the `metadata` block beside the `parameters`
 */
export function glossaryAnswer<T>(parameters: T[]) {
  return {
    metadata: { api_version: '1', schema_version: '1', warnings: [] as unknown[] },
    parameters,
  }
}

// `/api/coverage?provider=dwd&network=observation`, as the backend's `discover()` answers it, cut
// down to the one resolution, dataset and parameter the tests pick. Every key it sends is here,
// and `satisfies` has `nuxt typecheck` hold the fixture to the contract. A fresh copy per call, so
// a test that changes its answer changes no other test's.
export function dailyClimateSummaryCoverage() {
  return coverageAnswer({
    daily: {
      description: null,
      datasets: {
        climate_summary: {
          description: 'Daily station observations (temperature, pressure, precipitation, sunshine duration, etc.) for Germany.',
          parameters: [{
            name: 'temperature_air_max_2m',
            name_original: 'txk',
            unit_type: 'temperature',
            unit: 'degree_celsius',
            description: 'Daily maximum of temperature at 2 m height.',
          }],
        },
      },
    },
  } satisfies ProviderNetworkCoverageResponse)
}
