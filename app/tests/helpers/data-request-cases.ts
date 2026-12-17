import type { DataSettings } from '../../app/types/data-settings.type'
import type { DataRequest } from '../../app/utils/data-request'
import { explorerQuery } from '../../app/utils/explorer-request'
import { historyRequestQuery } from '../../app/utils/history-request'
import { kostraQuery } from '../../app/utils/kostra'
import { dwdStripesQuery } from '../../app/utils/stripes-source'

// The requests the tools make, built by the functions the tools build them with (`explorerQuery`, `dwdStripesQuery`, `kostraQuery`, `historyRequestQuery`), so that a key a tool
// starts to send is in a case, and no snippet can lack it without `tests/unit/data-request.test.ts` saying so. They are the input of the snippets file
// (`tests/fixtures/data-request-snippets.json`), which `tests/ui/test_app_get_this_data.py` holds to the library and to the command line.

export const ORIGIN = 'https://wetterdienst.example.org'

/** The Explorer's settings as it starts them (`startingSettings` of `ExplorerTool.vue`) */
const SETTINGS: DataSettings = {
  shape: 'long',
  skipEmpty: false,
  skipThreshold: 0.95,
  skipCriteria: 'min',
  dropNulls: true,
  useNearbyStationDistance: 1.0,
  stationDistanceHomogeneous: 40,
  stationDistanceHeterogeneous: 20,
  useStationDistancePerParameter: {},
  minGainOfValuePairs: 0.10,
  numAdditionalStations: 3,
}
const APP = { friendlyLabels: true, convertUnits: true, units: {} as Record<string, string | undefined> }
const DAILY = { provider: 'dwd', network: 'observation', resolution: 'daily', dataset: 'climate_summary', parameters: ['temperature_air_mean_2m', 'precipitation_amount'] }
const POINT = { latitude: 50.79, longitude: 13.79, elevation: 700 }

export interface Case { name: string, request: DataRequest }

export const CASES: Case[] = [
  {
    name: 'explorer-values',
    request: {
      operation: 'values',
      query: explorerQuery({ mode: 'station', parameterSelection: DAILY, stationIds: ['00011', '05779'], dateRange: { startDate: '2020-01-01', endDate: '2020-01-31' }, settings: SETTINGS, app: APP }),
    },
  },
  {
    name: 'explorer-values-a-day-and-no-names',
    request: {
      operation: 'values',
      query: explorerQuery({
        mode: 'station',
        parameterSelection: { ...DAILY, parameters: ['temperature_air_mean_2m'] },
        stationIds: ['00011'],
        dateRange: { startDate: '2020-05' },
        settings: { ...SETTINGS, shape: 'wide', skipEmpty: true, skipThreshold: 0.5, skipCriteria: 'mean', dropNulls: false, humanize: false, convertUnits: false },
        app: { ...APP, units: { temperature: 'degree_fahrenheit', speed: 'knots' } },
      }),
    },
  },
  {
    name: 'explorer-values-forecast-lead-time',
    request: {
      operation: 'values',
      query: explorerQuery({
        mode: 'station',
        parameterSelection: { provider: 'dwd', network: 'dmo', resolution: 'hourly', dataset: 'icon', parameters: ['temperature_air_2m'] },
        stationIds: ['10382'],
        settings: SETTINGS,
        app: APP,
        leadTime: 'long',
      }),
    },
  },
  {
    name: 'explorer-interpolate',
    request: {
      operation: 'interpolate',
      query: explorerQuery({
        mode: 'interpolation',
        parameterSelection: DAILY,
        stationIds: [],
        point: POINT,
        dateRange: { startDate: '2020-01-01', endDate: '2020-01-31' },
        settings: { ...SETTINGS, stationDistanceHomogeneous: 60, useStationDistancePerParameter: { precipitation_amount: 10 } },
        app: APP,
      }),
    },
  },
  {
    // every option of an estimate away from the library's default, so that none of them can be left out unseen
    name: 'explorer-interpolate-all-changed',
    request: {
      operation: 'interpolate',
      query: explorerQuery({
        mode: 'interpolation',
        parameterSelection: DAILY,
        stationIds: [],
        point: POINT,
        dateRange: { startDate: '2020-01-01', endDate: '2020-01-31' },
        settings: { ...SETTINGS, stationDistanceHomogeneous: 55, stationDistanceHeterogeneous: 25, useNearbyStationDistance: 2, minGainOfValuePairs: 0.2, numAdditionalStations: 5, useStationDistancePerParameter: { precipitation_amount: 12 } },
        app: APP,
      }),
    },
  },
  {
    name: 'explorer-summarize-all-changed',
    request: {
      operation: 'summarize',
      query: explorerQuery({
        mode: 'summary',
        parameterSelection: DAILY,
        stationIds: [],
        point: { latitude: 53.55, longitude: 9.99 },
        dateRange: { startDate: '2020-01-01', endDate: '2020-01-31' },
        settings: { ...SETTINGS, stationDistanceHomogeneous: 55, stationDistanceHeterogeneous: 25, minGainOfValuePairs: 0.2, numAdditionalStations: 5, useStationDistancePerParameter: { precipitation_amount: 12 } },
        app: APP,
      }),
    },
  },
  {
    name: 'explorer-summarize',
    request: {
      operation: 'summarize',
      query: explorerQuery({ mode: 'summary', parameterSelection: DAILY, stationIds: [], point: { latitude: 53.55, longitude: 9.99 }, dateRange: { startDate: '2020-01-01', endDate: '2020-01-31' }, settings: SETTINGS, app: APP }),
    },
  },
  {
    name: 'stripes-dwd',
    request: { operation: 'values', query: dwdStripesQuery('temperature', '00433', { temperature: 'degree_celsius' }) },
  },
  {
    name: 'stripes-precipitation',
    request: { operation: 'values', query: dwdStripesQuery('precipitation', '02290', { precipitation: 'millimeter' }) },
  },
  {
    name: 'history',
    request: { operation: 'history', query: historyRequestQuery({ provider: 'dwd', network: 'observation', parameters: 'daily/kl', stations: '01048,04411', sections: ['name', 'geography'] }) },
  },
  {
    name: 'history-all-sections',
    request: { operation: 'history', query: historyRequestQuery({ provider: 'dwd', network: 'observation', parameters: 'daily/climate_summary', stations: '01048', sections: [] }) },
  },
  {
    name: 'kostra',
    request: { operation: 'kostra', query: kostraQuery({ latitude: 50.7313, longitude: 13.7516 }, '2020') },
  },
  {
    name: 'kostra-2010r',
    request: { operation: 'kostra', query: kostraQuery({ latitude: 53.55, longitude: 9.99 }, '2010R') },
  },
  {
    // the words a shell and Python both read as something: quotes, a dollar and a command substitution, a backtick, a backslash, a newline, a space and non-ASCII
    name: 'hostile-text',
    request: {
      operation: 'values',
      query: {
        provider: 'dwd',
        network: 'observation',
        parameters: 'daily/climate_summary/temperature_air_mean_2m',
        stations: 'a\'b"c$(echo x)`y`\\z\nü ö,USW 00094728',
        timestamp: '2020-01-01/2020-01-02',
      },
    },
  },
]
