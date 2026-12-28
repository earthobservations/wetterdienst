import { registerEndpoint } from '@nuxt/test-utils/runtime'
import { getQuery, setResponseHeader, setResponseStatus } from 'h3'
import { afterEach, describe, expect, it } from 'vitest'
import { countsStations, fetchCounted, refusesProgress, streamMaximum } from '~/utils/values-stream'

const head = { metadata: { api_version: '1', counts: { stations: 3, rows: 0 }, warnings: [] }, settings: { shape: 'long' } }
const row = (station_id: string) => ({ station_id, value: 1 })
const progress = (done: number) => ({ progress: { stations_done: done, stations_total: 3 } })
const end = { end: { counts: { stations: 2, rows: 2 }, warnings: [{ code: 'station-without-rows' }] } }
const ndjson = (...lines: unknown[]) => lines.map(line => `${JSON.stringify(line)}\n`).join('')

let unregister: (() => void) | undefined
afterEach(() => unregister?.())

/** Serves `/api/values` with the answers in turn, and gives the queries asked */
function serve(...answers: { body: unknown, type?: string, status?: number }[]) {
  const asked: Record<string, unknown>[] = []
  unregister = registerEndpoint('/api/values', (event) => {
    asked.push(getQuery(event))
    const { body, type, status } = answers[Math.min(asked.length, answers.length) - 1]!
    setResponseStatus(event, status ?? 200)
    setResponseHeader(event, 'content-type', type ?? 'application/x-ndjson')
    return typeof body === 'string' ? body : JSON.stringify(body)
  })
  return asked
}

function read(maximum = 0) {
  const counts: string[] = []
  const answer = fetchCounted('/api/values', { query: { stations: 'a,b,c' }, retry: false }, { maximum, onProgress: ({ done, total }) => counts.push(`${done}/${total}`) })
  return { answer, counts }
}

describe('values read as a stream', () => {
  it('asks for progress lines and answers as the JSON would, counting each station', async () => {
    const asked = serve({ body: ndjson(head, progress(0), row('a'), progress(1), progress(2), row('c'), progress(3), end) })
    const { answer, counts } = read()
    expect(await answer).toEqual({
      metadata: { api_version: '1', counts: { stations: 2, rows: 2 }, warnings: [{ code: 'station-without-rows' }] },
      settings: { shape: 'long' },
      values: [row('a'), row('c')],
    })
    expect(counts).toEqual(['0/3', '1/3', '2/3', '3/3'])
    expect(asked).toEqual([{ stations: 'a,b,c', format: 'ndjson', with_progress: 'true' }])
  })

  it('takes a JSON answer for what it is', async () => {
    serve({ body: { values: [row('a')] }, type: 'application/json' })
    expect(await read().answer).toEqual({ values: [row('a')] })
  })

  it('fails with the status and the problem of the error line, after the one more try of a 502', async () => {
    const problem = { status: 502, detail: 'the source failed' }
    const asked = serve({ body: ndjson(head, progress(0), { error: problem }) })
    await expect(read().answer).rejects.toMatchObject({ statusCode: 502, data: problem })
    expect(asked).toHaveLength(2)
  })

  it('asks once more after a 502 that came after rows, as a JSON request would', async () => {
    const asked = serve(
      { body: ndjson(head, progress(0), row('a'), progress(1), { error: { status: 502, detail: 'x' } }) },
      { body: ndjson(head, row('a'), row('c'), end) },
    )
    expect((await read().answer)!.values).toEqual([row('a'), row('c')])
    expect(asked).toHaveLength(2)
  })

  it('keeps what was read where it runs out of time, and does not ask again', async () => {
    const asked = serve({ body: ndjson(head, progress(0), row('a'), progress(1), { error: { status: 504, type: 'urn:wetterdienst:problem:request-timeout' } }) })
    const answer = (await read().answer)!
    expect(answer.values).toEqual([row('a')])
    expect(answer.metadata.warnings).toEqual([expect.objectContaining({ code: 'timeout-partial' })])
    expect(answer.metadata.counts.rows).toBe(1)
    expect(asked).toHaveLength(1)
  })

  it.each([
    ['its time ran out before any station was read', 'request-timeout', []],
    ['the data provider did not answer', 'upstream-timeout', [progress(1), row('a')]],
  ])('fails with the 504 where %s', async (_, kind, read_) => {
    const asked = serve({ body: ndjson(head, progress(0), ...read_, { error: { status: 504, type: `urn:wetterdienst:problem:${kind}` } }) })
    await expect(read().answer).rejects.toMatchObject({ statusCode: 504 })
    expect(asked).toHaveLength(1)
  })

  it('fails where the answer has no end', async () => {
    serve({ body: ndjson(head, progress(0), row('a')) })
    await expect(read().answer).rejects.toThrow('ended before it was complete')
  })

  it('gives up for the JSON answer where the rows pass the limit', async () => {
    serve({ body: ndjson(head, row('a'), row('a'), row('a'), end) })
    expect(await read(2).answer).toBeNull()
  })

  it('has the problem of an error status as data, as a JSON request has', async () => {
    const problem = { type: 'urn:wetterdienst:problem:limit-exceeded', detail: 'too many stations', status: 400 }
    serve({ body: problem, type: 'application/problem+json', status: 400 })
    await expect(read().answer).rejects.toMatchObject({ statusCode: 400, data: problem })
  })

  it('knows the refusal of a server without progress lines', async () => {
    serve({ body: { status: 422, detail: 'x', errors: [{ loc: ['query', 'with_progress'], msg: 'Extra inputs are not permitted' }] }, type: 'application/problem+json', status: 422 })
    expect(refusesProgress(await read().answer.catch(error => error))).toBe(true)
    expect(refusesProgress({ statusCode: 422, data: { errors: [{ loc: ['query', 'stations'] }] } })).toBe(false)
  })
})

describe('which requests are counted', () => {
  const records = [{ start_timestamp: '2000-01-01T00:00:00Z', end_timestamp: '2030-01-01T00:00:00Z' }]
  const input = { resolution: 'daily' as const, records: [...records, ...records], stationCount: 2, parameterCount: 1, tidy: true, range: { startDate: '2020-01-01', endDate: '2020-01-10' } }

  it('counts two or more stations whose rows fit the limit of one answer', () => {
    expect(countsStations(input, 500_000)).toBe(true)
    expect(countsStations(input, 0)).toBe(true)
    expect(countsStations({ ...input, stationCount: 1, records }, 500_000)).toBe(false)
    expect(countsStations(input, 19)).toBe(false)
    expect(countsStations(input, 20)).toBe(true)
  })

  it('holds a stream to the lower of the two row limits, where the server sets one', () => {
    expect(streamMaximum({ max_rows: 500_000, max_stream_rows: 100_000 })).toBe(100_000)
    expect(streamMaximum({ max_rows: 500_000, max_stream_rows: 10_000_000 })).toBe(500_000)
    expect(streamMaximum({ max_rows: 0, max_stream_rows: 100 })).toBe(100)
    expect(streamMaximum({ max_rows: 0, max_stream_rows: 0 })).toBe(0)
  })

  it('asks for JSON where the rows cannot be estimated', () => {
    expect(countsStations({ ...input, records: [{}, {}], range: {} }, 500_000)).toBe(false)
  })
})
