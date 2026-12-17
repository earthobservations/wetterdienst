// The measures the comparison of two stations shows (GH-4826): the seven that DWD publishes as monthly values, which the page rolls up to
// a month and a year over the years both stations have (`compare-rollup.ts`). All are DWD's own monthly values (`dwd/observation`,
// `monthly/climate_summary` and `monthly/climate_indices`), none is made by wetterdienst from days.

export type MeasureId = 'temperatureMean' | 'temperatureMax' | 'temperatureMin' | 'precipitation' | 'sunshine' | 'frostDays' | 'summerDays'

/** How the twelve months make the year: the mean of the monthly means (as DWD makes its annual mean) or the sum of the months */
export type YearRule = 'mean' | 'sum'

export interface CompareMeasure {
  id: MeasureId
  /** The dataset of `monthly/<dataset>/<parameter>`: the indices are a dataset of their own, with their own list of stations */
  dataset: 'climate_summary' | 'climate_indices'
  /** The name of the parameter, as the REST API calls it */
  parameter: string
  year: YearRule
  /** The decimals of a value, of the year and of a month */
  digits: number
  /** Whether it is a temperature, whose difference is a number of kelvin and not of degrees Celsius */
  temperature: boolean
  /** The key of the catalog of the measure's name as the table writes it */
  label: string
  /** How a month's chart is drawn: a total is a bar, a mean a line */
  chart: 'bars' | 'lines'
}

export const COMPARE_MEASURES: readonly CompareMeasure[] = [
  { id: 'temperatureMean', dataset: 'climate_summary', parameter: 'temperature_air_mean_2m', year: 'mean', digits: 1, temperature: true, label: 'compare.measure.temperatureMean', chart: 'lines' },
  { id: 'temperatureMax', dataset: 'climate_summary', parameter: 'temperature_air_max_2m_mean', year: 'mean', digits: 1, temperature: true, label: 'compare.measure.temperatureMax', chart: 'lines' },
  { id: 'temperatureMin', dataset: 'climate_summary', parameter: 'temperature_air_min_2m_mean', year: 'mean', digits: 1, temperature: true, label: 'compare.measure.temperatureMin', chart: 'lines' },
  { id: 'precipitation', dataset: 'climate_summary', parameter: 'precipitation_amount', year: 'sum', digits: 0, temperature: false, label: 'compare.measure.precipitation', chart: 'bars' },
  { id: 'sunshine', dataset: 'climate_summary', parameter: 'sunshine_duration', year: 'sum', digits: 0, temperature: false, label: 'compare.measure.sunshine', chart: 'bars' },
  { id: 'frostDays', dataset: 'climate_indices', parameter: 'count_days_frost', year: 'sum', digits: 0, temperature: false, label: 'compare.measure.frostDays', chart: 'bars' },
  { id: 'summerDays', dataset: 'climate_indices', parameter: 'count_days_summer', year: 'sum', digits: 0, temperature: false, label: 'compare.measure.summerDays', chart: 'bars' },
]

/** The key of the catalog of what a figure of the measure is of: the mean or the total, of the year or of the month */
export const basisKey = (measure: Pick<CompareMeasure, 'year'>, scope: 'year' | 'month'): string => `compare.basis.${scope}${measure.year === 'mean' ? 'Mean' : 'Sum'}`

/** The parameter of a request: `monthly/<dataset>/<parameter>` */
export const measureParameter = (measure: CompareMeasure): string => `monthly/${measure.dataset}/${measure.parameter}`

/** The measure of a series of an answer, by its dataset and parameter; undefined for a series the page did not ask for */
export function measureOfSeries(series: { dataset: string, parameter: string }): CompareMeasure | undefined {
  return COMPARE_MEASURES.find(measure => measure.dataset === series.dataset && measure.parameter === series.parameter)
}

/**
 * The stations the page offers: the list of the monthly climate indices, whose every station has the climate summary as well (the 37 stations that
 * have only the summary are left out). A station of the list may still lack a measure over the years asked for (one that never measured the sunshine):
 * its row then has no figure, and the page says so.
 */
export const STATION_LIST_PARAMETERS = 'monthly/climate_indices'
