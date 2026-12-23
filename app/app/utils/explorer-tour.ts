// The six steps of the Explorer's tour (GH-5035), over the copy of the tool that holds its example
// (`components/ExplorerTour.vue`): the rain of the flood of August 2002 at Zinnwald-Georgenfeld.
import type { TourStep } from '~/composables/useGuidedTour'

/** The example of the "About" of the Explorer (`i18n/about/explorer.en.md`, which a unit test holds this to), with the settings the table of the tour is read with */
export const EXPLORER_TOUR_EXAMPLE: Record<string, string> = {
  provider: 'dwd',
  network: 'observation',
  resolution: 'daily',
  dataset: 'climate_summary',
  parameters: 'precipitation_amount',
  mode: 'station',
  stations: '05779',
  startDate: '2002-08-11',
  endDate: '2002-08-13',
  shape: 'long',
  skipEmpty: 'false',
  dropNulls: 'true',
}

/** What the steps read of the tool, and set in it (`ExplorerTool.vue`) */
export interface ExplorerTourTool {
  tourStatus: {
    dataReady: boolean
    dataFailure: string | null
    placeReady: boolean
    placeFailed: boolean
    answered: boolean
    hasRows: boolean
    chartFailed: boolean
    pending: boolean
    fetchFailure: string | null
  }
  fetchValues: () => void
  refetchValues: () => void
  showView: (view: 'table' | 'graph', options?: { compact?: boolean }) => void
}

export function explorerTourSteps(
  t: (key: string, values?: Record<string, unknown>) => string,
  tool: () => ExplorerTourTool | null | undefined,
  phone: () => boolean,
  /** The result stands under the choices and not beside them (below 72 rem, `ToolWorkbench`) */
  oneColumn: () => boolean,
): TourStep[] {
  const status = () => tool()?.tourStatus
  const dataFailure = () => status()?.dataFailure ?? null
  const placeFailure = () => dataFailure() ?? (status()?.placeFailed ? t('stationSelection.loadFailed') : null)
  const answered = () => status()?.answered ?? false
  const shown = () => answered() && !!status()?.hasRows
  const valuesFailure = () => {
    const failed = status()?.fetchFailure
    if (failed)
      return `${t('dataViewer.fetchError')}${t('common.colon')} ${failed}`
    // an answer with no rows: the hints would speak of numbers that are not there
    return answered() && !status()?.hasRows ? t('dataViewer.fetchError') : placeFailure()
  }
  // the values are asked for where a step needs them and they are not there: by "Show", by Back and Next, and after a Retry
  // The view is switched once for a step, not again while it stands: a reader given the buttons of a failed chart keeps the table they press
  let switched: string | null = null
  const showValues = (view: 'table' | 'graph') => () => {
    const now = status()
    if (!now)
      return
    if (!now.answered) {
      switched = null
      if (!now.pending && !now.fetchFailure && now.placeReady)
        tool()!.fetchValues()
      return
    }
    const compact = oneColumn()
    if (switched === `${view} ${compact}`)
      return
    switched = `${view} ${compact}`
    tool()!.showView(view, { compact })
  }

  return [
    {
      target: '[data-tour="data"]',
      title: () => t('tour.explorer.data.title'),
      text: () => t('tour.explorer.data.text'),
      ready: () => status()?.dataReady ?? false,
      failure: dataFailure,
    },
    {
      target: '[data-tour="place"]',
      title: () => t('tour.explorer.place.title'),
      text: () => t('tour.explorer.place.text'),
      ready: () => status()?.placeReady ?? false,
      failure: placeFailure,
    },
    {
      target: '[data-tour="show"]',
      title: () => t('tour.explorer.show.title'),
      text: () => t('tour.explorer.show.text', { button: t('common.fetch') }),
      nextLabel: () => t('common.fetch'),
      // "Show" asks again for what failed before: "Back" leaves the old failure standing
      action: () => {
        if (status()?.fetchFailure)
          tool()!.refetchValues()
      },
      ready: () => status()?.placeReady ?? false,
      failure: placeFailure,
    },
    {
      target: '[data-tour="result"]',
      title: () => t('tour.explorer.table.title'),
      text: () => [t('tour.explorer.table.text'), ...(phone() ? [t('tour.explorer.table.swipe')] : [])].join(' '),
      interactive: true,
      prepare: showValues('table'),
      ready: shown,
      failure: valuesFailure,
    },
    {
      target: '[data-tour="view"], [data-tour="result"]',
      // a chart that could not be drawn says so itself, with a Retry and a Reload, which then take clicks
      get interactive() {
        return status()?.chartFailed
      },
      title: () => t('tour.explorer.chart.title'),
      text: () => t('tour.explorer.chart.text'),
      prepare: showValues('graph'),
      ready: shown,
      failure: valuesFailure,
    },
    {
      target: '[data-tour="take"]',
      // the text says to download or to open "Get this data": both can be done from here
      interactive: true,
      title: () => t('tour.explorer.take.title'),
      text: () => t('tour.explorer.take.text', { button: t('getData.button') }),
      // back to the table, whose download is of the values (the chart's is of its picture)
      prepare: showValues('table'),
      ready: shown,
      failure: valuesFailure,
    },
  ]
}
