import type { Page } from '@playwright/test'
import type { Backend } from '../e2e/accessibility/mock-backend'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import process from 'node:process'
import { mockBackend } from '../e2e/accessibility/mock-backend'

// The answers the tools got of a backend on 29 December 2026, cut to what their pictures ask for. The station lists are
// the ones around the places shown, and a series of values is written once with its readings, not row by row
// (`unpacked` makes the rows again)

/** The instant of the recording: a picture's page takes it for now */
export const RECORDED_AT = new Date('2026-12-29T20:20:00Z')

export const recorded = (name: string): any => JSON.parse(readFileSync(join(process.cwd(), 'tests', 'pictures', `${name}.json`), 'utf8'))

export function unpacked(answer: { values: Record<string, [string, number | null, string?][]> }) {
  const values = Object.entries(answer.values).flatMap(([series, rows]) => {
    const [station_id, resolution, dataset, parameter] = series.split('|')
    return rows.map(([timestamp, value, quality_flags]) => ({ station_id, resolution, dataset, parameter, timestamp, value, quality_flags: quality_flags ?? null }))
  })
  return { ...answer, values }
}

/** Gives the recorded answer to a request of `/api/<path>`, or nothing for one the tool's recording has not */
export type Answers = (path: string, query: URLSearchParams) => unknown

/** The answers that are data: one of these that the recording has not fails the picture, or it would show made-up ones */
const DATA = ['alerts', 'coverage', 'history', 'interpolate', 'issues', 'kostra', 'radar/frames', 'stations', 'statistics', 'storm-cells', 'summarize', 'values']

/** `mockBackend`, with the recording asked before it */
export async function recordedBackend(page: Page, baseURL: string, answers: Answers): Promise<Backend> {
  const backend = await mockBackend(page, baseURL, {}, RECORDED_AT)
  const origin = new URL(baseURL).origin
  let inFlight = 0
  let lastAnswer = 0
  await page.route(url => url.origin === origin && url.pathname.startsWith('/api/'), async (route) => {
    const url = new URL(route.request().url())
    const path = url.pathname.slice('/api/'.length)
    const body = answers(path, url.searchParams)
    if (body === undefined) {
      if (DATA.includes(path))
        backend.unanswered.push(`not recorded: ${path}`)
      return route.fallback()
    }
    inFlight++
    try {
      await route.fulfill({ json: body })
    }
    finally {
      inFlight--
      lastAnswer = Date.now()
    }
  })
  const rest = backend.idle
  // the recorded answers count too: quiet when neither has answered for a moment
  backend.idle = async () => {
    do
      await rest()
    while (await page.waitForTimeout(300).then(() => inFlight > 0 || Date.now() - lastAnswer < 300))
  }
  return backend
}
