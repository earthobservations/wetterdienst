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
})
