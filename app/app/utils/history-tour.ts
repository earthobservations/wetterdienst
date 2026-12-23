// The five steps of the History's tour (GH-5035), over the copy of the tool that holds the example of its "About": the
// history of Hamburg-Fuhlsbüttel
import type { TourStep } from '~/composables/useGuidedTour'

export const HISTORY_TOUR_EXAMPLE: Record<string, string> = {
  provider: 'dwd',
  network: 'observation',
  resolution: 'daily',
  dataset: 'climate_summary',
  stations: '01975',
}

export type HistoryTourSection = 'geography' | 'device' | 'missing_data'

/** What the steps read of the tool, and do in it (`HistoryTool.vue`) */
export interface HistoryTourTool {
  tourStatus: {
    placeReady: boolean
    placeFailed: boolean
    answered: boolean
    pending: boolean
    /** The sections the first station's history has */
    sections: HistoryTourSection[]
    fetchFailure: string | null
  }
  fetchHistory: () => void
  refetchHistory: () => void
  openSection: (section: HistoryTourSection) => void
}

export function historyTourSteps(
  t: (key: string, values?: Record<string, unknown>) => string,
  tool: () => HistoryTourTool | null | undefined,
  phone: () => boolean,
): TourStep[] {
  const status = () => tool()?.tourStatus
  const placeFailure = () => status()?.placeFailed ? t('stationSelection.loadFailed') : null
  const failureOf = (section: HistoryTourSection) => () => {
    const now = status()
    if (now?.fetchFailure)
      return `${t('history.error')}${t('common.colon')} ${now.fetchFailure}`
    // an answer without the section: the hint would speak of a table that is not there
    return now?.answered && !now.sections.includes(section) ? t('history.noneFound') : placeFailure()
  }
  // the history is asked for where a step needs it, and the step's section opened once, so that the reader can close it
  let opened: HistoryTourSection | null = null
  const show = (section: HistoryTourSection) => () => {
    const now = status()
    if (!now)
      return
    if (!now.answered) {
      opened = null
      if (!now.pending && !now.fetchFailure && now.placeReady)
        tool()!.fetchHistory()
      return
    }
    if (opened === section)
      return
    opened = section
    tool()!.openSection(section)
  }
  const sectionStep = (section: HistoryTourSection, key: string, title: string): TourStep => ({
    target: `[data-tour="history-${section}"]`,
    interactive: true,
    title: () => t(`tour.history.${key}.title`),
    // a phone shows a part of the table's columns: the hint says how to reach the others
    text: () => [t(`tour.history.${key}.text`, { section: t(title) }), ...(phone() ? [t(`tour.history.${key}.swipe`)] : [])].join(' '),
    prepare: show(section),
    ready: () => !!status()?.answered && status()!.sections.includes(section),
    failure: failureOf(section),
  })

  return [
    {
      target: '[data-tour="history-station"]',
      title: () => t('tour.history.station.title'),
      text: () => t('tour.history.station.text'),
      ready: () => status()?.placeReady ?? false,
      failure: placeFailure,
    },
    {
      target: '[data-tour="history-show"]',
      title: () => t('tour.history.show.title'),
      text: () => t('tour.history.show.text', { button: t('common.fetch') }),
      nextLabel: () => t('common.fetch'),
      action: () => {
        if (status()?.fetchFailure)
          tool()!.refetchHistory()
      },
      ready: () => status()?.placeReady ?? false,
      failure: placeFailure,
    },
    sectionStep('geography', 'moves', 'history.geographyHistory'),
    sectionStep('device', 'instruments', 'history.deviceHistory'),
    sectionStep('missing_data', 'gaps', 'history.missingDataHistory'),
  ]
}
