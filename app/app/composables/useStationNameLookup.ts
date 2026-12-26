import type { MaybeRefOrGetter } from 'vue'
import type { Station } from '#shared/types/api'
import { isPlaceQuery } from '#shared/utils/places'
import { API_ANSWER } from '~/utils/api-answer'
import { withinDeadline } from '~/utils/within-deadline'

/** The most stations of its own that a text may match for the backend to be asked for more */
export const FEW_MATCHES = 5

/** How long after the last key the backend is asked */
export const LOOKUP_DEBOUNCE_MS = 300

/** How long the count told to a screen reader waits for the lookup, before the list's own is told */
export const LOOKUP_ANNOUNCE_WAIT_MS = 4000

/**
 * What the backend is asked besides the name: the stations whose name holds the text as words, or whose place is also
 * called that. A threshold this high leaves the names that are only similar out ("Münchberg" is no "Munich"). Every
 * one of them is asked for, not the best few: a caller's list may be a part of the network's (the stripes' long records),
 * and the best few could all be stations it has not.
 */
const LOOKUP_QUERY = { name_threshold: '0.99', rank: '1000' }

/**
 * The stations of a list's network that the backend finds for a text by another name of their place ("Munich" finds
 * München, GH-5108), which the search of a loaded list, a match of the name's text, does not.
 *
 * The backend (`GET /api/stations?name=`) is asked only where the browser is online, the list is there, the text can be
 * a name (`isPlaceQuery`) and the list matches fewer than `FEW_MATCHES` stations of its own. It is asked after a pause
 * in typing, and the request is given up after `CATALOGUE_TIMEOUT_MS` or when the text changes. A lookup that fails says
 * nothing and leaves the list as it is. An answer is kept, so that a text typed again is not asked again.
 *
 * @param options What the lookup is of
 * @param options.text The text of the search
 * @param options.query The network the list is of (`provider`, `network`, `parameters`), or nothing for no lookup
 * @param options.own How many stations the list matches itself
 * @param options.listed Whether the list is there
 * @returns `ids`: the stations found for the text as it is, best first. `searched`: whether the text is one the backend
 * is asked about. `pending`: the answer is still awaited. `overdue`: it has been for `LOOKUP_ANNOUNCE_WAIT_MS`
 */
export function useStationNameLookup(options: {
  text: MaybeRefOrGetter<string>
  query: MaybeRefOrGetter<Record<string, string | undefined> | undefined>
  own: MaybeRefOrGetter<number>
  listed: MaybeRefOrGetter<boolean>
}) {
  const online = useOnline()
  const text = computed(() => toValue(options.text).trim())
  // one text for what is asked and of what: a change of either is another lookup
  const key = computed(() => {
    const query = toValue(options.query)
    if (!query || !toValue(options.listed) || !isPlaceQuery(text.value) || toValue(options.own) >= FEW_MATCHES)
      return ''
    return JSON.stringify([query, text.value])
  })

  const answers = shallowReactive(new Map<string, string[]>())
  const failed = ref('')
  const overdue = ref(false)
  let request: AbortController | null = null
  let pause: ReturnType<typeof setTimeout> | undefined
  let patience: ReturnType<typeof setTimeout> | undefined

  function stop() {
    clearTimeout(pause)
    clearTimeout(patience)
    request?.abort()
    request = null
  }

  async function ask(asked: string) {
    const [query, name] = JSON.parse(asked) as [Record<string, string>, string]
    const mine = request = new AbortController()
    try {
      const answer = await withinDeadline((signal) => {
        signal.addEventListener('abort', () => mine.abort())
        return $fetch<{ stations: Station[] }>('/api/stations', { query: { ...query, name, ...LOOKUP_QUERY }, signal: mine.signal, retry: 0, ...API_ANSWER })
      })
      if (!mine.signal.aborted)
        answers.set(asked, [...new Set((answer.stations ?? []).map(station => station.station_id))])
    }
    catch {
      // a lookup that was given up for another text is nobody's failure; one that failed leaves the list as it is
      if (request === mine)
        failed.value = asked
    }
  }

  // offline is no part of the key: an answer that is there stays when the connection drops, and what was not asked is when it returns
  watch([key, online], ([now, connected]) => {
    stop()
    failed.value = ''
    overdue.value = false
    if (!now || !connected || answers.has(now))
      return
    pause = setTimeout(() => void ask(now), LOOKUP_DEBOUNCE_MS)
    patience = setTimeout(() => overdue.value = true, LOOKUP_ANNOUNCE_WAIT_MS)
  }, { immediate: true })
  onScopeDispose(stop)

  return {
    ids: computed(() => answers.get(key.value) ?? []),
    searched: computed(() => key.value !== '' && (online.value || answers.has(key.value))),
    pending: computed(() => key.value !== '' && online.value && !answers.has(key.value) && failed.value !== key.value),
    overdue: computed(() => overdue.value),
  }
}

/**
 * What a live region is to say: `source`, a moment after it or the text it is about last changed, and nothing from the
 * change until then, so that the same words said of another text are said again.
 */
export function useSettledAnnouncement(source: () => string, about: () => string) {
  const said = ref('')
  const wanted = [computed(source), computed(about)]
  watch(wanted, () => said.value = '')
  watchDebounced(wanted, ([value]) => said.value = value ?? '', { debounce: 600 })
  return said
}

/**
 * The stations of a list that a lookup found and the list did not match itself, in the lookup's order: what is put
 * behind the list's own matches. A station the lookup names and the list has not is none of the list's.
 *
 * @param list The stations of the list
 * @param own The ones it matched itself
 * @param ids What the lookup found
 */
export function lookedUp<S extends { station_id: string }>(list: readonly S[], own: ReadonlyArray<{ station_id: string }>, ids: readonly string[]): S[] {
  if (!ids.length)
    return []
  const wanted = new Set(ids)
  for (const station of own)
    wanted.delete(station.station_id)
  const byId = new Map<string, S>()
  for (const station of list) {
    if (wanted.has(station.station_id))
      byId.set(station.station_id, station)
  }
  return [...wanted].map(id => byId.get(id)).filter((station): station is S => !!station)
}
