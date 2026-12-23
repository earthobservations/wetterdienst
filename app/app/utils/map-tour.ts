// The four steps of the Map's tour (GH-5035), over the copy of the tool that opens at the example of its "About": the
// measuring station Hamburg-Fuhlsbüttel
import type { TourStep } from '~/composables/useGuidedTour'

export const MAP_TOUR_EXAMPLE: Record<string, string> = { layer: 'measured', station: '01975' }

/** What the steps read of the map, and set in it (`MapTool.vue`) */
export interface MapTourTool {
  tourStatus: {
    listReady: boolean
    listFailed: boolean
    /** The station of the example is picked */
    picked: boolean
    /** The card of the measurements names its station */
    measuredReady: boolean
    measuredFailed: boolean
    warningsReady: boolean
    warningsFailed: boolean
  }
  showWarnings: (on: boolean) => void
}

export function mapTourSteps(
  t: (key: string, values?: Record<string, unknown>) => string,
  tool: () => MapTourTool | null | undefined,
  oneColumn: () => boolean,
): TourStep[] {
  const status = () => tool()?.tourStatus
  const listFailure = () => status()?.listFailed ? t('mapTool.stationsFailed') : null
  const hideWarnings = () => tool()?.showWarnings(false)

  return [
    {
      target: '[data-tour="map-layers"]',
      title: () => t('tour.map.layers.title'),
      text: () => t('tour.map.layers.text'),
      prepare: hideWarnings,
      ready: () => status()?.listReady ?? false,
      failure: listFailure,
    },
    {
      target: '[data-tour="map-stage"]',
      title: () => t('tour.map.station.title'),
      // a window too narrow for two columns has the panel under the map, out of sight
      text: () => t(oneColumn() ? 'tour.map.station.textBelow' : 'tour.map.station.text'),
      prepare: hideWarnings,
      ready: () => status()?.picked ?? false,
      failure: listFailure,
    },
    {
      target: '[data-tour="map-measured"]',
      title: () => t('tour.map.values.title'),
      text: () => t('tour.map.values.text', { values: t('mapTool.openExplorer'), history: t('mapTool.openHistory') }),
      prepare: hideWarnings,
      ready: () => status()?.measuredReady ?? false,
      failure: () => listFailure() ?? (status()?.measuredFailed ? t('mapTool.stationsFailed') : null),
    },
    {
      target: '[data-tour="map-stage"]',
      title: () => t('tour.map.warnings.title'),
      text: () => t('tour.map.warnings.text', { button: t('warnings.chip') }),
      prepare: () => tool()?.showWarnings(true),
      ready: () => status()?.warningsReady ?? false,
      failure: () => listFailure() ?? (status()?.warningsFailed ? t('warnings.failed') : null),
    },
  ]
}
