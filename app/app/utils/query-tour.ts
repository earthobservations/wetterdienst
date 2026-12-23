// The five steps of the Query page's tour (GH-5035), over the copy of the page that starts with the example of its "About"
import type { TourStep } from '~/composables/useGuidedTour'
import { QUERY_EXAMPLE_MEAN } from './query-examples'

export const QUERY_TOUR_EXAMPLE: Record<string, string> = { sql: QUERY_EXAMPLE_MEAN }

/** What the steps read of the page, and do in it (`QueryTool.vue`) */
export interface QueryTourTool {
  tourStatus: {
    busy: boolean
    /** The result's rows, or null while there is none */
    rows: number | null
    /** What the last run said it failed with, else empty */
    failure: string
  }
  runQuery: () => void
  showTable: () => void
}

export function queryTourSteps(
  t: (key: string, values?: Record<string, unknown>) => string,
  tool: () => QueryTourTool | null | undefined,
): TourStep[] {
  const status = () => tool()?.tourStatus
  const answered = () => !!status()?.rows && !status()!.busy
  const failure = () => {
    const now = status()
    if (!now || now.busy)
      return null
    // a result with no rows: the hints would speak of rows that are not there
    return now.failure || (now.rows === 0 ? t('queryPage.empty') : null)
  }
  // the query is run where a step needs its result: by "Run", by Back and Next, and after a Retry
  const showResult = () => {
    const now = status()
    if (!now || now.busy || now.failure)
      return
    if (now.rows === null)
      tool()!.runQuery()
    else
      tool()!.showTable()
  }

  return [
    {
      target: '[data-tour="query-examples"], [data-tour="query-editor"]',
      title: () => t('tour.query.example.title'),
      text: () => t('tour.query.example.text', { button: t('queryPage.examplesLabel') }),
    },
    {
      target: '[data-tour="query-editor"]',
      title: () => t('tour.query.names.title'),
      text: () => t('tour.query.names.text'),
    },
    {
      target: '[data-tour="query-run"]',
      title: () => t('tour.query.run.title'),
      text: () => t('tour.query.run.text', { button: t('queryPage.run') }),
      nextLabel: () => t('queryPage.run'),
      // "Run" asks again for what failed before: "Back" leaves the old failure standing
      action: () => {
        if (status()?.failure)
          tool()!.runQuery()
      },
    },
    {
      target: '[data-tour="query-result"]',
      interactive: true,
      title: () => t('tour.query.result.title'),
      text: () => t('tour.query.result.text', { button: t('queryPage.view.chart') }),
      prepare: showResult,
      ready: answered,
      failure,
    },
    {
      target: '[data-tour="query-take"]',
      interactive: true,
      title: () => t('tour.query.take.title'),
      text: () => t('tour.query.take.text', { button: t('queryPage.exportCsv') }),
      prepare: showResult,
      ready: answered,
      failure,
    },
  ]
}
