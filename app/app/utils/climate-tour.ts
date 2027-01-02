// The five steps of the tour of the climate of a place (GH-4791), over the copy of the tool that holds the example of its "About": Hamburg-Fuhlsbüttel
import type { TourStep } from '~/composables/useGuidedTour'

export const CLIMATE_TOUR_EXAMPLE: Record<string, string> = { station: '01975' }

export type ClimateTourView = 'chart' | 'days' | 'records'

/** What the steps read of the tool, and do in it (`ClimateTool.vue`) */
export interface ClimateTourTool {
  tourStatus: {
    stationReady: boolean
    /** The list of the stations, or the station of the example, that could not be asked for */
    stationFailed: boolean
    view: ClimateTourView
    /** The chart's read, which the records are made of as well, and the threshold days' */
    chart: { drawn: boolean, failure: string | null }
    days: { drawn: boolean, failure: string | null }
  }
  showView: (view: ClimateTourView) => void
}

export function climateTourSteps(
  t: (key: string, values?: Record<string, unknown>) => string,
  tool: () => ClimateTourTool | null | undefined,
): TourStep[] {
  const status = () => tool()?.tourStatus
  const stationFailure = () => status()?.stationFailed ? t('stationSelection.loadFailed') : null

  /** A step of a view: it is shown when the step is reached, and asks for what it needs then */
  function viewStep(view: ClimateTourView, target: string): TourStep {
    const read = () => status()?.[view === 'days' ? 'days' : 'chart']
    return {
      target,
      title: () => t(`tour.climate.${view}.title`),
      text: () => t(`tour.climate.${view}.text`),
      prepare: () => {
        const now = status()
        if (now?.stationReady && now.view !== view)
          tool()!.showView(view)
      },
      ready: () => status()?.view === view && (read()?.drawn ?? false),
      failure: () => stationFailure() ?? read()?.failure ?? null,
    }
  }

  return [
    {
      target: '[data-tour="climate-station"]',
      title: () => t('tour.climate.station.title'),
      text: () => t('tour.climate.station.text', { change: t('compare.change') }),
      ready: () => status()?.stationReady ?? false,
      failure: stationFailure,
    },
    viewStep('chart', '[data-tour="climate-chart"]'),
    viewStep('days', '[data-tour="climate-days"]'),
    viewStep('records', '[data-testid="climate-records-warmestYears"]'),
    {
      target: '[data-testid="share-button"]',
      title: () => t('tour.climate.share.title'),
      text: () => t('tour.climate.share.text', { button: t('share.button') }),
    },
  ]
}
