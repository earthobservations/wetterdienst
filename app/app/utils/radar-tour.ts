// The four steps of the Radar's tour (GH-5035), over a copy of the tool with the radar's picture of now. The radar is
// live: there may be no rain at all, or no forecast, and the steps are true then too
import type { TourStep } from '~/composables/useGuidedTour'

export const RADAR_TOUR_EXAMPLE: Record<string, string> = {}

/** What the steps read of the tool, and do in it (`RadarTool.vue`) */
export interface RadarTourTool {
  tourStatus: {
    /** A picture is on the map */
    ready: boolean
    /** The list of the pictures is in */
    listed: boolean
    hasForecast: boolean
    failure: string | null
  }
  play: () => void
}

export function radarTourSteps(
  t: (key: string, values?: Record<string, unknown>) => string,
  tool: () => RadarTourTool | null | undefined,
): TourStep[] {
  const status = () => tool()?.tourStatus
  const ready = () => status()?.ready ?? false
  const failure = () => status()?.failure ?? null
  // only of a list that is in: one that is loading, or failed, says nothing about a forecast
  const noForecast = () => !!status()?.listed && !status()!.hasForecast

  return [
    {
      target: '[data-testid="radar-player"]',
      title: () => t('tour.radar.play.title'),
      text: () => t(noForecast() ? 'tour.radar.play.none' : 'tour.radar.play.text', { button: t('radar.play') }),
      nextLabel: () => t('radar.play'),
      action: () => tool()!.play(),
      ready,
      failure,
    },
    {
      target: '[data-testid="radar-player"]',
      title: () => t('tour.radar.forecast.title'),
      text: () => t(noForecast() ? 'tour.radar.forecast.none' : 'tour.radar.forecast.text', { observed: t('radar.observed') }),
      ready,
      failure,
    },
    {
      target: '[data-testid="radar-legend"]',
      title: () => t('tour.radar.legend.title'),
      text: () => t('tour.radar.legend.text'),
      ready: () => status()?.listed ?? false,
      failure,
    },
    {
      target: '[data-testid="radar-position"]',
      title: () => t('tour.radar.position.title'),
      text: () => t('tour.radar.position.text', { button: t('location.button') }),
    },
  ]
}
