import { describe, expect, it } from 'vitest'
import { UnexpectedAnswerError } from '../../app/utils/api-answer'
import { backendFailure, describeRequestError, failureOfFetch, failureOfRead, isOutage, isRequestFailure } from '../../app/utils/request-error'

// a translation that shows which message it was asked for, with its named values
const t = (key: string, named?: Record<string, unknown>) => `${key}${named ? JSON.stringify(named) : ''}`

describe('backendFailure', () => {
  it('keeps the backend\'s reason where its body gives one', () => {
    expect(backendFailure(422, 'Unprocessable Entity', { detail: 'Unknown station' })).toEqual({ kind: 'backendDetail', status: 422, detail: 'Unknown station' })
  })

  it('keeps the status text where the body gives none, and leaves any other body out', () => {
    expect(backendFailure(502, 'Bad Gateway', null)).toEqual({ kind: 'backend', status: 502, statusText: 'Bad Gateway' })
    expect(backendFailure(502, 'Bad Gateway', '<html>proxy page</html>')).toEqual({ kind: 'backend', status: 502, statusText: 'Bad Gateway' })
  })
})

describe('describeRequestError', () => {
  it.each([
    [{ kind: 'requestFailed' }, 'common.requestFailed'],
    [{ kind: 'stationNotFound' }, 'widget.stationNotFound'],
    [{ kind: 'backend', status: 502, statusText: 'Bad Gateway' }, 'common.backendError{"status":502} Bad Gateway'],
    [{ kind: 'backend', status: 502, statusText: '' }, 'common.backendError{"status":502}'],
    [{ kind: 'backendDetail', status: 422, detail: 'Unknown station' }, 'common.backendErrorDetail{"status":422,"detail":"Unknown station"}'],
    [{ kind: 'text', text: 'Failed to fetch' }, 'Failed to fetch'],
  ] as const)('writes %j through the translation', (error, expected) => {
    expect(describeRequestError(error, t)).toBe(expected)
  })
})

/** The failure of a request as ofetch makes it: a `FetchError` with the answer's status, or none where nothing answered */
function fetchError(status?: number) {
  const error = new Error('[GET] "/api/stations": failed') as Error & { response?: { status: number }, statusCode?: number }
  error.name = 'FetchError'
  if (status !== undefined) {
    error.response = { status }
    error.statusCode = status
  }
  return error
}

describe('isOutage (GH-4964): a failure that says nothing of whether the place is there', () => {
  it.each([
    ['no answer at all', fetchError()],
    ['a 429', fetchError(429)],
    ['a 408, which the app asks again for', fetchError(408)],
    ['a 409', fetchError(409)],
    ['a 425', fetchError(425)],
    ['a 500', fetchError(500)],
    ['a 502', fetchError(502)],
    ['a 503', fetchError(503)],
    ['a 504', fetchError(504)],
    ['an answer that is no answer of the API', new UnexpectedAnswerError('a page')],
    ['the status of useFetch\'s error, where it holds no response', { statusCode: 503 }],
  ])('is one: %s', (_name, error) => {
    expect(isOutage(error)).toBe(true)
  })

  it.each([
    ['a 404, the answer that it is not there', fetchError(404)],
    ['a 400', fetchError(400)],
    ['a 422', fetchError(422)],
    ['a request that was given up', Object.assign(new Error('aborted'), { name: 'AbortError' })],
    ['a request given up inside ofetch\'s error', Object.assign(fetchError(), { cause: { name: 'AbortError' } })],
    ['a bug in the code around the request', new TypeError('x is undefined')],
    ['nothing', null],
  ])('is not one: %s', (_name, error) => {
    expect(isOutage(error)).toBe(false)
  })

  it('tells a failure of a request from any other error', () => {
    expect(isRequestFailure(fetchError(404))).toBe(true)
    expect(isRequestFailure(new UnexpectedAnswerError('a page'))).toBe(true)
    expect(isRequestFailure(new TypeError('x is undefined'))).toBe(false)
  })
})

describe('failureOfRead (GH-4964): what a run says of a read of the catalogue that failed', () => {
  it('has the backend\'s own words where it answered', () => {
    const error = Object.assign(fetchError(503), { data: { detail: 'The server is busy.' } })
    expect(failureOfRead(error)).toEqual({ kind: 'backendDetail', status: 503, detail: 'The server is busy.' })
  })

  it('says the request failed where nothing answered, and does not give ofetch\'s message', () => {
    const error = Object.assign(new Error('[GET] "/api/coverage?provider=dwd": <no response> Failed to fetch'), { name: 'FetchError' })
    expect(failureOfRead(error)).toEqual({ kind: 'requestFailed' })
  })
})

describe('failureOfFetch (GH-4981): what a read of the values says where nothing answered', () => {
  it('says the request failed for a plain fetch that the browser could not complete, whatever its words', () => {
    for (const message of ['Failed to fetch', 'Load failed', 'NetworkError when attempting to fetch resource.'])
      expect(failureOfFetch(new TypeError(message))).toEqual({ kind: 'requestFailed' })
  })

  it('says it for what ofetch throws where no answer came, without its request in front of the message', () => {
    const error = Object.assign(new Error('[GET] "/api/stations?stations=01001": <no response> Failed to fetch'), { name: 'FetchError' })
    expect(failureOfFetch(error)).toEqual({ kind: 'requestFailed' })
  })

  it('has the backend\'s own words where it answered', () => {
    expect(failureOfFetch(Object.assign(fetchError(503), { data: { detail: 'The server is busy.' } }))).toEqual({ kind: 'backendDetail', status: 503, detail: 'The server is busy.' })
  })
})
