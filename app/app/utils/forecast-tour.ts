// The three steps of the Forecast's tour (GH-5035), over the copy of the tool that holds the example of its "About":
// Hamburg-Fuhlsbüttel, MOSMIX station 10147. The forecast is live, so the steps name no value of it
import type { TourStep } from '~/composables/useGuidedTour'

export const FORECAST_TOUR_EXAMPLE: Record<string, string> = { station: '10147' }

/** What the steps read of the tool (`MeteogramTool.vue`) */
export interface ForecastTourTool {
  tourStatus: {
    stationReady: boolean
    /** The forecast is shown */
    ready: boolean
    failure: string | null
    /** When DWD issued the run shown, as the answer says */
    issuedAt: string | null
    /** The server's clock less this device's, in ms */
    clockSkew: number
    /** The list of runs offers more than the newest */
    earlierRuns: boolean
  }
}

export function forecastTourSteps(
  t: (key: string, values?: any) => string,
  tool: () => ForecastTourTool | null | undefined,
  runTime: (iso: string) => string,
  phone: () => boolean,
  now: () => number = Date.now,
): TourStep[] {
  const status = () => tool()?.tourStatus
  const ready = () => status()?.ready ?? false
  const failure = () => status()?.failure ?? null

  // which run is on the screen and how old it is, said of the run itself, so that it is true on any day and at night
  function runText() {
    const issued = status()?.issuedAt
    const said = [t('tour.forecast.run.text', { latest: t('meteogram.runLatest') })]
    if (issued) {
      const hours = (now() + status()!.clockSkew - new Date(issued).getTime()) / 3_600_000
      said.push(t('tour.forecast.run.issued', { time: runTime(issued) }))
      said.push(hours < 1 ? t('tour.forecast.run.ageUnder') : t('tour.forecast.run.age', Math.round(hours)))
    }
    said.push(t('tour.forecast.run.cycle'))
    if (status()?.earlierRuns)
      said.push(t('tour.forecast.run.earlier'))
    return said.join(' ')
  }

  return [
    {
      target: '[data-tour="forecast-station"]',
      title: () => t('tour.forecast.place.title'),
      text: () => t('tour.forecast.place.text', { change: t('compare.change') }),
      ready: () => status()?.stationReady ?? false,
      failure,
    },
    {
      target: '[data-tour="forecast-chart"]',
      title: () => t('tour.forecast.curves.title'),
      // on a phone the chart is a strip to swipe, and the hint covers its lower part
      interactive: true,
      text: () => [t('tour.forecast.curves.text', { compact: t('meteogram.chart.viewCompact') }), ...(phone() ? [t('tour.forecast.curves.swipe')] : [])].join(' '),
      ready,
      failure,
    },
    {
      target: '[data-tour="forecast-run"]',
      title: () => t('tour.forecast.run.title'),
      text: runText,
      ready,
      failure,
    },
  ]
}
