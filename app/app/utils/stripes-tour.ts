// The four steps of the Climate stripes' tour (GH-5035), over the copy of the tool that holds the example of its "About":
// Hohenpeißenberg from 1781
import type { TourStep } from '~/composables/useGuidedTour'

export const STRIPES_TOUR_EXAMPLE: Record<string, string> = { station: '02290', start_year: '1781' }

/** What the steps read of the tool, and do in it (`StripesTool.vue`) */
export interface StripesTourTool {
  tourStatus: {
    stationReady: boolean
    listFailed: boolean
    drawn: boolean
    pending: boolean
    failure: string | null
  }
  drawStripes: () => void
}

export function stripesTourSteps(
  t: (key: string, values?: Record<string, unknown>) => string,
  tool: () => StripesTourTool | null | undefined,
): TourStep[] {
  const status = () => tool()?.tourStatus
  const listFailure = () => status()?.listFailed ? t('stationSelection.loadFailed') : null
  const drawFailure = () => listFailure() ?? status()?.failure ?? null
  const draw = () => {
    const now = status()
    if (now?.stationReady && !now.drawn && !now.pending && !now.failure)
      tool()!.drawStripes()
  }
  const drawn = () => status()?.drawn ?? false

  return [
    {
      target: '[data-tour="stripes-station"]',
      title: () => t('tour.stripes.station.title'),
      text: () => t('tour.stripes.station.text', { button: t('common.fetch') }),
      nextLabel: () => t('common.fetch'),
      // what failed before is asked for again by this press, as by the button it stands for
      action: () => {
        if (status()?.failure)
          tool()!.drawStripes()
      },
      ready: () => status()?.stationReady ?? false,
      failure: listFailure,
    },
    {
      target: '[data-tour="stripes-chart"]',
      title: () => t('tour.stripes.colours.title'),
      text: () => t('tour.stripes.colours.text'),
      prepare: draw,
      ready: drawn,
      failure: drawFailure,
    },
    {
      target: '[data-tour="stripes-years"]',
      title: () => t('tour.stripes.years.title'),
      text: () => t('tour.stripes.years.text', { button: t('common.fetch') }),
      prepare: draw,
      ready: drawn,
      failure: drawFailure,
    },
    {
      target: '[data-tour="stripes-take"]',
      interactive: true,
      title: () => t('tour.stripes.take.title'),
      text: () => t('tour.stripes.take.text', { button: t('stripes.downloadImage') }),
      prepare: draw,
      ready: drawn,
      failure: drawFailure,
    },
  ]
}
