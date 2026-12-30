import { mountSuspended } from '@nuxt/test-utils/runtime'
import { describe, expect, it } from 'vitest'
import LimitNotice from '~/components/LimitNotice.vue'

const props = {
  refusal: { limit: 'files' as const, maximum: 1000, requested: 2557, fitsDays: 7000 },
  stationCount: 2,
  parameterCount: 3,
  window: null,
  canApply: false,
  csvHref: null,
  maxStreamRows: 0,
}

describe('limitNotice for a refusal of files', () => {
  it.each([
    ['a file holds every parameter', { filesByParameter: false }, 'choose a shorter date range or fewer stations. You have selected 2 stations.'],
    ['a point, a file holds every parameter', { filesByParameter: false, point: true }, 'To see it here, choose a shorter date range.'],
    ['each parameter has files of its own', { filesByParameter: true }, 'fewer parameters or fewer stations. You have selected 2 stations and 3 parameters.'],
  ])('says what helps where %s', async (_, more, advice) => {
    const notice = await mountSuspended(LimitNotice, { props: { ...props, ...more } })
    expect(notice.text()).toContain(advice)
    expect(notice.text().includes('parameter')).toBe(more.filesByParameter)
  })

  // a file of `chmi`'s daily values holds a station's whole record: 100 stations are too many for any dates
  it.each([
    ['each parameter has files of its own', { filesByParameter: true }, 'choose fewer parameters or fewer stations. You have selected 100 stations and 11 parameters.'],
    ['a file holds every parameter', { filesByParameter: false }, 'Remove stations from the selection'],
    ['a point, each parameter has files of its own', { filesByParameter: true, point: true }, 'To see it here, choose fewer parameters.'],
  ])('advises no shorter date range where none fits and %s', async (_, more, advice) => {
    const refusal = { limit: 'files' as const, maximum: 1000, requested: 1100 }
    const notice = await mountSuspended(LimitNotice, {
      props: { ...props, refusal, stationCount: 100, parameterCount: 11, ...more },
    })
    expect(notice.text()).toContain('Too many files for one request')
    expect(notice.text()).toContain(advice)
    expect(notice.text()).not.toMatch(/date range|period/i)
  })
})
