import { mountSuspended, registerEndpoint } from '@nuxt/test-utils/runtime'
import { afterEach, describe, expect, it, onTestFinished, vi } from 'vitest'
import { clearNuxtData, clearNuxtState, useRouter } from '#app'
import AppCommandPalette from '~/components/AppCommandPalette.vue'
import AskTheWeather from '~/components/AskTheWeather.vue'
import { DEFAULT_PLACE } from '~/composables/usePlace'
import { dayValues, rainValues, summerValues } from '../e2e/accessibility/ask-backend'
import { providersAnswer } from '../nuxt/fixtures/providers'

// An answer about a town that arrives while a picked language is still loading its messages (GH-5147): the address is written once the move has ended, onto the
// page in the new language, and the move is not cancelled. Both ways to such an answer: a town chosen in the search, and the check of a saved station that lacks
// the daily climate summary (GH-4881). This project has the app's own URLs, a path for each language.

const ANDECHS = { station_id: '00125', name: 'Andechs-Rothenfeld', region: 'Bayern', latitude: 47.9794, longitude: 11.1888, elevation: 680, start_timestamp: null, end_timestamp: null }

/** The look-up of the nearest station waits here, until the test lets it go */
let answer: Promise<void> = Promise.resolve()
let answered = false
registerEndpoint('/api/stations', async (event) => {
  const query = new URL(event.path, 'http://localhost').searchParams
  // the gauge is not in the daily climate summary's list; the forecast points are none of this test's business
  if (query.get('stations') || query.get('network') === 'mosmix')
    return { stations: [] }
  await answer
  answered = true
  return { stations: [ANDECHS] }
})
registerEndpoint('/api/providers', () => providersAnswer())
registerEndpoint('/api/values', (event) => {
  const query = new URL(event.path, 'http://localhost').searchParams
  const station = query.get('stations') ?? ''
  if (query.get('network') === 'mosmix')
    return { values: rainValues(station) }
  return { values: query.get('parameters')?.startsWith('monthly/') ? summerValues(station) : dayValues(station, query.get('timestamp')) }
})

const gauge = { kind: 'station' as const, name: 'Kirchheim gauge', region: 'Bayern', latitude: 48.17, longitude: 11.75, station: { provider: 'dwd', network: 'observation', id: '02600' } }

type Ask = Awaited<ReturnType<typeof mountSuspended>>

async function chooseSavedGauge(wrapper: Ask) {
  await wrapper.find('[data-testid="saved-places-button"]').trigger('keydown', { key: 'Enter' })
  const entry = () => [...document.body.querySelectorAll<HTMLElement>('[role="menuitem"]')].find(item => item.textContent?.includes(gauge.name))
  await vi.waitFor(() => expect(entry()).toBeDefined())
  entry()!.click()
}

async function chooseTownInSearch(wrapper: Ask) {
  await wrapper.find('[data-testid="place-button"]').trigger('click')
  await vi.waitFor(() => expect(wrapper.findComponent(AppCommandPalette).exists()).toBe(true))
  wrapper.findComponent(AppCommandPalette).vm.$emit('town', { name: 'Bad Tölz', region: 'Bayern, Germany', latitude: 47.761, longitude: 11.5596 })
}

afterEach(async () => {
  clearNuxtData()
  await useRouter().replace('/')
  await vi.waitFor(() => expect(useNuxtApp().$i18n.locale.value).toBe('en'))
})

describe('an answer that arrives while a language is loading (GH-5147)', () => {
  it.each([
    ['a saved station without the climate summary', chooseSavedGauge, 'Kirchheim gauge'],
    ['a town chosen in the search', chooseTownInSearch, 'Bad Tölz'],
  ])('is written after the move, onto the page in that language: %s', async (_, choose, name) => {
    await useRouter().replace('/')
    clearNuxtState('place')
    usePlace().place.value = DEFAULT_PLACE
    useSavedPlaces().save(gauge)
    let release!: () => void
    answer = new Promise<void>(resolve => (release = resolve))
    answered = false
    const wrapper = await mountSuspended(AskTheWeather, { attachTo: document.body, route: '/' })
    onTestFinished(() => wrapper.unmount())
    let arriveMessages!: () => void
    const messages = new Promise<void>(resolve => (arriveMessages = resolve))
    let loading = false
    onTestFinished(useNuxtApp().hook('i18n:beforeLocaleSwitch', async ({ newLocale }) => {
      if (newLocale === 'de') {
        loading = true
        await messages
      }
    }))
    const router = useRouter()
    await choose(wrapper)
    const move = navigateTo({ path: '/de', query: router.currentRoute.value.query }, { replace: true })
    await vi.waitFor(() => expect(loading).toBe(true))
    release()
    await vi.waitFor(() => expect(answered).toBe(true))
    await vi.waitFor(() => expect(usePlace().place.value).toMatchObject({ name, id: '00125' }))
    // nothing is written while the move is under way
    expect(router.currentRoute.value.query.lat).toBeUndefined()
    arriveMessages()
    expect(await move).toBeFalsy()
    await vi.waitFor(() => expect(router.currentRoute.value.query.placeName).toBe(name))
    expect(router.currentRoute.value.path).toBe('/de')
  }, 40_000)
})
