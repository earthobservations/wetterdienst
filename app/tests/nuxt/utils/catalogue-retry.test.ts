import { registerEndpoint } from '@nuxt/test-utils/runtime'
import { setResponseStatus } from 'h3'
import { beforeEach, describe, expect, it } from 'vitest'
import { API_FETCH_FOR_PAGE } from '../../../app/utils/api-answer'
import { RETRY_TRANSIENT } from '../../../app/utils/fetch-retry'

// The catalogue reads (the providers, a network's coverage, the glossary, the version) ask a failed GET once more under the rule of the other reads (GH-4981, as GH-4960 decided
// for them): at once for a 502 or a 503, never for a 500 (the backend's own failure, which asking again doubles) or a 504 (the source was too slow, and a second request is as slow).
// They went by ofetch's own default, one immediate second try on 500, 502, 503 and 504. That every read uses these options is held by `tests/unit/catalogue-reads.test.ts`.

describe('the options of a read of the catalogue for a page', () => {
  it('are the rule of the other reads, with the answer check and the limit of the page', () => {
    expect(API_FETCH_FOR_PAGE.retryStatusCodes).toEqual(RETRY_TRANSIENT.retryStatusCodes)
    expect(API_FETCH_FOR_PAGE.onResponse).toBeTypeOf('function')
    expect(API_FETCH_FOR_PAGE.onResponseError).toBe(RETRY_TRANSIENT.onResponseError)
  })

  describe('as a useFetch has them', () => {
    let asked: number
    let statuses: number[]
    beforeEach(() => {
      asked = 0
      statuses = []
      registerEndpoint('/api/glossary', (event) => {
        const status = statuses[Math.min(asked, statuses.length - 1)]!
        asked++
        setResponseStatus(event, status)
        return status === 200 ? { parameters: [] } : { detail: 'x' }
      })
    })
    const read = async (key: string) => {
      const { error, data } = await useFetch('/api/glossary', { key, ...API_FETCH_FOR_PAGE })
      return { error: error.value, data: data.value }
    }

    it.each([500, 504])('does not ask again for a %i', async (status) => {
      statuses = [status, 200]
      const { error } = await read(`catalogue-${status}`)
      expect(asked).toBe(1)
      expect(error).toBeTruthy()
    })

    it.each([502, 503])('asks again at once for a %i, and has the answer', async (status) => {
      statuses = [status, 200]
      const { error, data } = await read(`catalogue-${status}`)
      expect(asked).toBe(2)
      expect(error).toBeFalsy()
      expect(data).toEqual({ parameters: [] })
    })
  })
})
