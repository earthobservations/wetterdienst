// The four steps of the Heavy rainfall's tour (GH-5035), over the copy of the tool at the point of the example of its
// "About", in Berlin
import type { TourStep } from '~/composables/useGuidedTour'

export const KOSTRA_TOUR_EXAMPLE: Record<string, string> = { lat: '52.52', lon: '13.4' }

/** What the steps read of the tool, and do in it (`KostraTool.vue`) */
export interface KostraTourTool {
  tourStatus: {
    /** The table is in hand */
    ready: boolean
    /** What the tool says of a table it does not have, else null */
    failure: string | null
  }
  showLongestReturn: () => void
}

/** The row and the cell of the example: 60 minutes, once in 100 years */
const ROW = '[data-testid="kostra-table"] tr[data-minutes="60"]'

export function kostraTourSteps(
  t: (key: string, values?: Record<string, unknown>) => string,
  tool: () => KostraTourTool | null | undefined,
): TourStep[] {
  const ready = () => tool()?.tourStatus.ready ?? false
  const failure = () => tool()?.tourStatus.failure ?? null
  // the column of 100 years is the last, which a narrow window has to be scrolled to
  const showColumn = () => {
    if (ready())
      tool()!.showLongestReturn()
  }

  return [
    {
      target: '[data-testid="kostra-panel"]',
      title: () => t('tour.kostra.point.title'),
      text: () => t('tour.kostra.point.text'),
      ready,
      failure,
    },
    {
      target: '[data-testid="kostra-stage-map"]',
      title: () => t('tour.kostra.cell.title'),
      text: () => t('tour.kostra.cell.text'),
      ready,
      failure,
    },
    {
      target: `[data-testid="kostra-table"] thead, ${ROW}`,
      interactive: true,
      title: () => t('tour.kostra.table.title'),
      text: () => t('tour.kostra.table.text'),
      prepare: showColumn,
      ready,
      failure,
    },
    {
      target: `${ROW} td[data-years="100"]`,
      title: () => t('tour.kostra.tolerance.title'),
      text: () => t('tour.kostra.tolerance.text'),
      prepare: showColumn,
      ready,
      failure,
    },
  ]
}
