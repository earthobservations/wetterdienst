import { UnexpectedAnswerError } from './api-answer'
import { describeApiError } from './api-error'
import { RETRY_TRANSIENT } from './fetch-retry'

/**
 * Why a request of a page failed, kept as data and not as the message: a message is written in the
 * language of the moment it was made, and a language switch while it is shown would leave it in the
 * old one. The page translates it when it renders (see {@link describeRequestError}).
 *
 * `text` is words that are not the app's to translate: the REST API's own reason, or a browser's
 * message for a request nothing answered.
 */
export type RequestError
  = | { kind: 'requestFailed' }
    | { kind: 'stationNotFound' }
    | { kind: 'backend', status: number, statusText: string }
    | { kind: 'backendDetail', status: number, detail: string }
    | { kind: 'text', text: string }

/**
 * The failure of a request the backend answered with an error: its reason when its body gives one,
 * its status text when not; any other body, such as a proxy's error page, is left out.
 */
export function backendFailure(status: number, statusText: string, body: unknown): RequestError {
  const detail = describeApiError(body)
  return detail ? { kind: 'backendDetail', status, detail } : { kind: 'backend', status, statusText }
}

/** Write the failure in the language `t` translates to. */
export function describeRequestError(error: RequestError, t: (key: string, named?: Record<string, unknown>) => string): string {
  switch (error.kind) {
    case 'requestFailed':
      return t('common.requestFailed')
    case 'stationNotFound':
      return t('widget.stationNotFound')
    case 'backend':
      // the status text is the server's own, in English, and is not translated
      return [t('common.backendError', { status: error.status }), error.statusText].filter(Boolean).join(' ')
    case 'backendDetail':
      return t('common.backendErrorDetail', { status: error.status, detail: error.detail })
    case 'text':
      return error.text
  }
}

/**
 * The failure of a read of the catalogue that a run waits for (GH-4964): the backend's own words where it answered; where nothing did, that the request
 * failed, and not ofetch's message (`[GET] "/api/coverage?...": <no response> Failed to fetch`), which says nothing a reader can use and names no table.
 */
export function failureOfRead(error: unknown): RequestError {
  const response = (error as { response?: Response } | null)?.response
  const failure = response ? backendFailure(response.status, response.statusText, (error as { data?: unknown }).data) : failureOfError(error)
  return failure.kind === 'text' ? { kind: 'requestFailed' } : failure
}

/**
 * The failure of a read of the values made with a plain `fetch` (the Forecast's, the widget's, the map's) or with `$fetch`, as the page tells it (GH-4981): the backend's own words
 * where it answered, and that the request failed where nothing did. A plain `fetch` that nothing answered rejects with a `TypeError` whose message is the browser's, in the browser's
 * language and its own wording ("Failed to fetch", "Load failed", "NetworkError when attempting to fetch resource."), which is no sentence of the app.
 */
export function failureOfFetch(error: unknown): RequestError {
  return error instanceof TypeError ? { kind: 'requestFailed' } : failureOfRead(error)
}

/**
 * The failure of a request that threw: a failure that {@link UnexpectedAnswerError} is is told as the backend's own
 * problem of that status (a proxy that caught the same answer gives that), any other by its message, or by the fact
 * that nothing answered where it has none.
 */
export function failureOfError(error: unknown): RequestError {
  if (error instanceof UnexpectedAnswerError)
    return backendFailure(error.statusCode, error.statusMessage, error.data)
  const message = (error as { message?: string } | null | undefined)?.message
  return message ? { kind: 'text', text: message } : { kind: 'requestFailed' }
}

/** Whether `error` is the failure of a request of the app (ofetch's `FetchError`, or an answer that is not the API's), and no other error: a bug in the code around it, a rejection of something else */
export function isRequestFailure(error: unknown): boolean {
  return error instanceof UnexpectedAnswerError || (error as { name?: string } | null | undefined)?.name === 'FetchError'
}

/**
 * Whether a request failed for a reason that says nothing about what it asked for (GH-4964): nobody answered, the backend or a proxy
 * answered a 5xx, a 429 or another status the app asks again for (a 408, 409 or 425: `RETRY_TRANSIENT`, so that one that stays is no "not found" either), or what answered was no answer of the API (`UnexpectedAnswerError`). A list that came back empty and a 404
 * are the opposite: the answer, that the place or the station is not there. Any other answer (a 400, a 422) is the request's own fault and
 * is neither; an error that is no failure of a request (a bug in the code around it) and a request that was given up (`AbortError`, which
 * the caller ignores) are not outages either, so a page never tells them as one.
 */
export function isOutage(error: unknown): boolean {
  if (error instanceof UnexpectedAnswerError)
    return true
  const failed = error as { name?: string, statusCode?: number, status?: number, response?: { status?: number }, cause?: { name?: string } } | null | undefined
  if (!failed || failed.name === 'AbortError' || failed.cause?.name === 'AbortError')
    return false
  const status = failed.response?.status ?? failed.statusCode ?? failed.status
  // a request nothing answered has no status: ofetch's own failure for it
  return status === undefined ? isRequestFailure(error) : status === 429 || status >= 500 || RETRY_TRANSIENT.retryStatusCodes.includes(status)
}
