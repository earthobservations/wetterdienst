import type { ExplorerTourTool } from '../../app/utils/explorer-tour'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { describe, expect, it, vi } from 'vitest'
import { EXPLORER_TOUR_EXAMPLE, explorerTourSteps } from '../../app/utils/explorer-tour'

// The six steps of the Explorer's tour (GH-5035): what each waits for, what it does, and what it says of a failure

function tool(status: Partial<ExplorerTourTool['tourStatus']> = {}) {
  return {
    tourStatus: { dataReady: true, dataFailure: null, placeReady: true, placeFailed: false, answered: false, hasRows: true, chartFailed: false, pending: false, fetchFailure: null, ...status },
    fetchValues: vi.fn(),
    refetchValues: vi.fn(),
    showView: vi.fn(),
  }
}

const t = (key: string) => key
const steps = (of: ExplorerTourTool, phone = false, oneColumn = phone) => explorerTourSteps(t, () => of, () => phone, () => oneColumn)

describe('the Explorer\'s tour', () => {
  it('shows the example of the About', () => {
    const about = readFileSync(fileURLToPath(new URL('../../i18n/about/explorer.en.md', import.meta.url)), 'utf-8')
    const link = /\]\(\/explorer\?([^)]+)\)/.exec(about)![1]!
    const { shape, skipEmpty, dropNulls, ...example } = EXPLORER_TOUR_EXAMPLE
    expect(example).toEqual(Object.fromEntries(new URLSearchParams(link)))
    expect([shape, skipEmpty, dropNulls]).toEqual(['long', 'false', 'true'])
  })

  it('has six steps, the third named for the button it stands for', () => {
    const all = steps(tool())
    expect(all).toHaveLength(6)
    expect(all.map(step => step.nextLabel?.())).toEqual([undefined, undefined, 'common.fetch', undefined, undefined, undefined])
  })

  it('tells to swipe on a phone alone', () => {
    expect(steps(tool(), true)[3]!.text()).toBe('tour.explorer.table.text tour.explorer.table.swipe')
    expect(steps(tool())[3]!.text()).toBe('tour.explorer.table.text')
  })

  it('asks for the values once they are needed, and not again while they are out, in or failed', () => {
    const needed = tool()
    steps(needed)[3]!.prepare!()
    expect(needed.fetchValues).toHaveBeenCalledOnce()
    for (const status of [{ pending: true }, { answered: true }, { fetchFailure: 'down' }, { placeReady: false }]) {
      const other = tool(status)
      steps(other)[3]!.prepare!()
      expect(other.fetchValues).not.toHaveBeenCalled()
    }
  })

  it('shows the chart at the fifth step and the table before and after', () => {
    const answered = tool({ answered: true })
    const all = steps(answered)
    for (const [index, view] of [[3, 'table'], [4, 'graph'], [5, 'table']] as const) {
      all[index]!.prepare!()
      expect(answered.showView).toHaveBeenLastCalledWith(view, { compact: false })
    }
  })

  it('closes the chart settings wherever the result stands under the choices', () => {
    const answered = tool({ answered: true })
    steps(answered, false, true)[4]!.prepare!()
    expect(answered.showView).toHaveBeenLastCalledWith('graph', { compact: true })
  })

  it('leaves the buttons of a chart that could not be drawn to the reader', () => {
    expect(steps(tool({ answered: true }))[4]!.interactive).toBe(false)
    expect(steps(tool({ answered: true, chartFailed: true }))[4]!.interactive).toBe(true)
  })

  it('switches the view once for a step, so that the reader keeps what they then press', () => {
    const answered = tool({ answered: true })
    const step = steps(answered)[4]!
    step.prepare!()
    step.prepare!()
    expect(answered.showView).toHaveBeenCalledOnce()
  })

  it('asks again by "Show" for what failed before', () => {
    const failed = tool({ fetchFailure: 'down' })
    steps(failed)[2]!.action!()
    expect(failed.refetchValues).toHaveBeenCalledOnce()
    const fine = tool()
    steps(fine)[2]!.action!()
    expect(fine.refetchValues).not.toHaveBeenCalled()
  })

  it('does not speak of numbers an answer without rows does not have', () => {
    const step = steps(tool({ answered: true, hasRows: false }))[3]!
    expect(step.ready!()).toBe(false)
    expect(step.failure!()).toBe('dataViewer.fetchError')
  })

  it('says what failed: the data, the stations, the values', () => {
    expect(steps(tool({ dataFailure: 'no coverage' }))[1]!.failure!()).toBe('no coverage')
    expect(steps(tool({ placeFailed: true }))[1]!.failure!()).toBe('stationSelection.loadFailed')
    expect(steps(tool({ fetchFailure: 'timed out' }))[3]!.failure!()).toBe('dataViewer.fetchErrorcommon.colon timed out')
    expect(steps(tool())[3]!.failure!()).toBeNull()
  })
})
