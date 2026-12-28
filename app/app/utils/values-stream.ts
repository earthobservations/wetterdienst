/**
 * The values of several stations read as the REST API's stream with progress lines (`with_progress`, GH-5219), and given
 * back as the answer `format=json` would be, so that nothing else of the app can tell which of the two was asked for.
 */
import type { RowEstimateInput, RowLimits } from './row-window'
import { describeWrongKind, UnexpectedAnswerError } from './api-answer'
import { RETRY_TRANSIENT } from './fetch-retry'
import { estimateRows } from './row-window'

/** How many of the stations of a request have been read */
export interface StationProgress {
  done: number
  total: number
}

type Line = Record<string, any>

/** A failure a stream tells as its last line, in the form a failed `$fetch` has: a status and the problem as `data` */
class StreamedError extends Error {
  statusCode: number
  data: Line

  constructor(problem: Line) {
    super(typeof problem.detail === 'string' ? problem.detail : 'The request failed')
    this.name = 'StreamedError'
    this.statusCode = typeof problem.status === 'number' ? problem.status : 500
    this.data = problem
  }
}

/**
 * The rows a request may come to and still be read as a stream, 0 for no limit: those of one body, so that the page
 * holds no more than it did, and those of a stream, where a server sets that limit lower (`max_stream_rows`).
 */
export function streamMaximum({ max_rows, max_stream_rows }: Pick<RowLimits, 'max_rows' | 'max_stream_rows'>): number {
  const set = [max_rows, max_stream_rows].filter(Boolean)
  return set.length ? Math.min(...set) : 0
}

/**
 * Whether a request is read as a stream that counts its stations: the values of two or more, and no more rows than
 * `maximum` ({@link streamMaximum}). A request that may be over it, or whose rows the page cannot estimate, is asked
 * for as JSON, which the server answers or refuses as ever.
 */
export function countsStations(input: RowEstimateInput & { stationCount: number }, maximum: number): boolean {
  if (input.stationCount < 2)
    return false
  if (!maximum)
    return true
  const { rows, unknown } = estimateRows(input)
  return rows !== null && !unknown && rows <= maximum
}

/** Whether a refusal is that of a server older than `with_progress`, which knows no such parameter */
export function refusesProgress(error: unknown): boolean {
  const failed = error as { statusCode?: number, data?: { errors?: { loc?: unknown[] }[] } } | null
  return (failed?.statusCode === 422 || failed?.statusCode === 400)
    && !!failed.data?.errors?.some(entry => entry.loc?.includes('with_progress'))
}

/**
 * What a stream that ran out of time had read, as the partial answer the JSON one gives then (`timeout-partial`, which
 * the page words itself). Asked for as JSON instead, it would wait for the station that ran out of time once more.
 */
function partialAnswer(head: Line, values: Line[]): Line {
  const counts = { stations: new Set(values.map(value => value.station_id)).size, rows: values.length }
  const warnings = [{ code: 'timeout-partial', message: 'The server ran out of time and returned only part of the stations.' }]
  return { ...head, metadata: { ...head.metadata, counts, warnings }, values }
}

/** The lines of a body as it arrives */
async function* linesOf(body: ReadableStream<Uint8Array>): AsyncGenerator<Line> {
  const reader = body.getReader()
  const decoder = new TextDecoder()
  let rest = ''
  let ended = false
  try {
    while (!ended) {
      const { value, done } = await reader.read()
      ended = done
      rest += done ? decoder.decode() : decoder.decode(value, { stream: true })
      const lines = rest.split('\n')
      rest = lines.pop()!
      for (const line of lines) {
        if (line)
          yield JSON.parse(line)
      }
    }
    // a last line without its newline is a line cut short
  }
  finally {
    // left before the end (a failure, too many rows): the request is given up with its body
    if (!ended)
      void reader.cancel().catch(() => {})
  }
}

/** The body of an error answer of a request asked for as a stream, as the problem a JSON request's error holds */
async function readProblem(error: any): Promise<void> {
  const body = error?.response?._data
  if (!(body && typeof body.getReader === 'function'))
    return
  const text = await new Response(body).text()
  try {
    error.response._data = JSON.parse(text)
  }
  catch {
    error.response._data = text
  }
}

export interface CountedRequest {
  /** the server's limit of the rows of one body, 0 for none */
  maximum: number
  onProgress: (progress: StationProgress) => void
}

/**
 * The answer of `url` read as a stream with progress lines. `null` where the stream is given up for the JSON answer:
 * it has more rows than `maximum` (the estimate was too low), and the server's refusal of it is the one to show.
 */
export async function fetchCounted(
  url: string,
  options: Record<string, any>,
  { maximum, onProgress }: CountedRequest,
  retried = false,
): Promise<Line | null> {
  let response: { headers: Headers, _data?: unknown }
  try {
    response = await ($fetch.raw as any)(url, {
      ...options,
      query: { ...options.query, format: 'ndjson', with_progress: true },
      responseType: 'stream',
    })
  }
  catch (error) {
    await readProblem(error)
    throw error
  }
  const type = response.headers.get('content-type') ?? ''
  const body = response._data as ReadableStream<Uint8Array> | undefined
  if (!body)
    throw new UnexpectedAnswerError(describeWrongKind(type))
  // a JSON answer to it is the answer all the same
  if (!/ndjson/i.test(type)) {
    const answer = await new Response(body).json().catch(() => null)
    if (!Array.isArray(answer?.values))
      throw new UnexpectedAnswerError(describeWrongKind(type))
    return answer
  }

  const values: Line[] = []
  let head: Line | undefined
  let done = 0
  for await (const line of linesOf(body)) {
    if (!head) {
      head = line
    }
    else if ('progress' in line) {
      done = line.progress.stations_done
      onProgress({ done, total: line.progress.stations_total })
    }
    else if ('error' in line) {
      // the one more try a failed status gets, as a JSON request gets it wherever it failed; not for a wait that the
      // stream does not tell
      const status = line.error?.status
      if (!retried && status !== 429 && status !== 503 && RETRY_TRANSIENT.retryStatusCodes.includes(status))
        return fetchCounted(url, options, { maximum, onProgress }, true)
      // the server's own time limit only: a provider that did not answer is a failure, as it is in JSON
      if (line.error?.type === 'urn:wetterdienst:problem:request-timeout' && (done || values.length))
        return partialAnswer(head, values)
      throw new StreamedError(line.error)
    }
    else if ('end' in line) {
      const { counts, warnings } = line.end
      return { ...head, metadata: { ...head.metadata, counts, warnings }, values }
    }
    else {
      values.push(line)
      if (maximum && values.length > maximum)
        return null
    }
  }
  throw new UnexpectedAnswerError('The answer of the API ended before it was complete.')
}
