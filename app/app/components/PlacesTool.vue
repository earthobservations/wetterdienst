<script setup lang="ts">
import type { DropdownMenuItem } from '@nuxt/ui'
import type { PlaceMatch } from '#shared/utils/places'
import type { SavedPlace } from '~/utils/saved-places'
import MapNotLoaded from '~/components/MapNotLoaded.vue'
import PlaceField from '~/components/PlaceField.vue'
import { draftOfTown, originOf, SAVED_PLACE_NAME_MAX, SAVED_PLACES_MAX, savedPlaceLine } from '~/utils/saved-places'
import { savedPlaceLink } from '~/utils/station-hits'
import { inWarningBox } from '~/utils/warnings'

// "My places" (GH-4793): the saved places (`useSavedPlaces`, at most ten, in the browser only) on one page, to add by name, rename, reorder, remove (with
// Undo, `useSavePlace`) and open in the Forecast, the Map or its warnings, with a map of them. It is the one place where the list is managed: the pickers'
// dropdown and the place dialog of "Ask the weather" only choose from it and link here. The map, and Leaflet with it, is loaded only where a place is
// saved, and nothing it does is missing from the list.
const SavedPlacesMap = defineAsyncComponent({
  loader: () => import('~/components/SavedPlacesMap.vue'),
  errorComponent: MapNotLoaded,
})

const { t } = useI18n()
const localePath = useAppLocalePath()
const { places, full, kept, defaultId, add, find, rename, move, setDefault } = useSavedPlaces()
const { removeEntry } = useSavePlace()

/**
 * What the last change came to, said once: a removal is told by its notice (`useSavePlace`), which a screen reader hears. Said only while it is still so:
 * another tab, which this page hears of, may have made another default or taken the place out.
 */
const said = shallowRef<{ text: string, holds: () => boolean } | null>(null)
const status = computed(() => said.value?.holds() ? said.value.text : '')
function say(text: string, holds: () => boolean) {
  said.value = { text, holds }
}
const held = (id: string) => places.value.find(one => one.id === id)
const root = useTemplateRef<HTMLElement>('root')

function entryElement(id: string) {
  return root.value?.querySelector<HTMLElement>(`[data-place="${CSS.escape(id)}"]`)
}
/** The focus to the menu of an entry; to its name's field while it is renamed; and where the entry is not in the list, to another, or to the search */
function focusMenu(id: string) {
  const entry = entryElement(id)
  const target = entry?.querySelector<HTMLElement>('[data-place-menu]')
    ?? entry?.querySelector<HTMLElement>('input')
    ?? root.value?.querySelector<HTMLElement>('[data-place-menu]')
  if (target)
    target.focus()
  else
    focusAdd()
}
function focusAdd() {
  root.value?.querySelector<HTMLElement>('[data-testid="place-field"]')?.focus()
}

async function onPick(place: PlaceMatch) {
  const draft = draftOfTown(place)
  if (!draft)
    return
  const same = find(draft)
  if (same) {
    // emptied first, so that the same words for the same place picked again are told again
    said.value = null
    await nextTick()
    say(t('places.already', { name: same.name }), () => !!held(same.id))
    return
  }
  const { result, entry } = add(draft)
  if (!entry) {
    // another tab has saved it, not heard of here until the list was read for this
    const other = result === 'exists' ? find(draft) : undefined
    if (other)
      say(t('places.already', { name: other.name }), () => !!held(other.id))
    if (result === 'full')
      say(t('savedPlaces.full', { max: SAVED_PLACES_MAX }), () => full.value)
    return
  }
  say(t('savedPlaces.saved', { name: entry.name }), () => !!held(entry.id))
  // the tenth place takes the field away, and the focus with it
  if (full.value) {
    await nextTick()
    focusMenu(entry.id)
  }
}

// ---- rename ------------------------------------------------------------------------------------------------------

const renaming = ref<string | null>(null)
const draftName = ref('')

async function startRename(entry: SavedPlace) {
  renaming.value = entry.id
  draftName.value = entry.name
  await nextTick()
  entryElement(entry.id)?.querySelector<HTMLInputElement>('input')?.select()
}
async function endRename(entry: SavedPlace, keep: boolean) {
  if (keep) {
    // an empty name, or an entry another tab has taken out: the field stays, or goes with the entry
    if (!rename(entry.id, draftName.value))
      return
    const name = held(entry.id)!.name
    say(t('savedPlaces.renamed', { name }), () => held(entry.id)?.name === name)
  }
  renaming.value = null
  await nextTick()
  focusMenu(entry.id)
}

// ---- the menu of an entry ----------------------------------------------------------------------------------------

async function moveEntry(entry: SavedPlace, step: -1 | 1) {
  move(entry.id, step)
  const index = places.value.findIndex(one => one.id === entry.id)
  // taken out by another tab, unheard until now: there is nothing to say of its place
  if (index < 0)
    return
  const total = places.value.length
  say(t('savedPlaces.moved', { name: entry.name, position: index + 1, total }), () => places.value[index]?.id === entry.id && places.value.length === total)
  await nextTick()
  focusMenu(entry.id)
}

function makeDefault(entry: SavedPlace) {
  setDefault(entry.id)
  if (defaultId.value === entry.id)
    say(t('savedPlaces.nowDefault', { name: entry.name }), () => defaultId.value === entry.id)
  void nextTick(() => focusMenu(entry.id))
}

async function remove(entry: SavedPlace) {
  const index = places.value.findIndex(one => one.id === entry.id)
  said.value = null
  // an Undo from the keyboard gives the focus to the entry that is back
  removeEntry(entry, () => void nextTick(() => focusMenu(entry.id)))
  await nextTick()
  const next = places.value[Math.min(index, places.value.length - 1)]
  if (next)
    focusMenu(next.id)
  else
    focusAdd()
}

/**
 * What an item of a menu does, run once the menu has closed: the menu gives the focus back to its button as it goes, which would take it from where
 * the action puts it (the name's field, the entry that has moved)
 */
let chosen: (() => void) | null = null
function afterMenu(event: Event) {
  const run = chosen
  chosen = null
  if (!run)
    return
  event.preventDefault()
  run()
}

function menuItems(entry: SavedPlace, index: number): DropdownMenuItem[][] {
  const item = (label: string, icon: string, run: () => void, more: DropdownMenuItem = {}): DropdownMenuItem => ({
    label,
    icon,
    ...more,
    onSelect: () => { chosen = run },
  })
  return [
    [
      item(t('places.moveUp'), 'i-ph-caret-up', () => void moveEntry(entry, -1), { disabled: index === 0 }),
      item(t('places.moveDown'), 'i-ph-caret-down', () => void moveEntry(entry, 1), { disabled: index === places.value.length - 1 }),
    ],
    [
      item(t('places.makeDefault'), entry.id === defaultId.value ? 'i-ph-check' : 'i-ph-house', () => makeDefault(entry), { disabled: entry.id === defaultId.value }),
      item(t('places.rename'), 'i-ph-pencil-simple', () => void startRename(entry)),
      item(t('places.remove'), 'i-ph-trash', () => void remove(entry)),
    ],
  ]
}

function links(entry: SavedPlace) {
  // a forecast station is picked as it is; any other entry has its position used for the station nearest to it. The name the reader gave is in no address
  const forecast = entry.station?.network === 'mosmix'
    ? { path: '/meteogram', query: { station: entry.station.id } }
    : { path: '/meteogram', query: { lat: String(entry.latitude), lon: String(entry.longitude), placeName: originOf(entry), ...(entry.region ? { placeRegion: entry.region } : {}) } }
  const map = savedPlaceLink(entry)
  return [
    { key: 'forecast', label: t('nav.meteogram'), to: localePath(forecast) },
    { key: 'map', label: t('nav.map'), to: localePath(map) },
    // DWD warns for Germany alone
    ...(inWarningBox(entry) ? [{ key: 'warnings', label: t('places.warnings'), to: `${localePath(map)}&warnings=1` }] : []),
  ]
}

/** A marker of the map was chosen: its entry comes into view and takes the focus */
function focusEntry(id: string) {
  const element = entryElement(id)?.querySelector<HTMLElement>('article')
  element?.scrollIntoView({ block: 'center' })
  element?.focus({ preventScroll: true })
}
</script>

<template>
  <div ref="root" class="page-body flex flex-col gap-6">
    <UCard>
      <div class="flex flex-col gap-2" data-testid="places-add">
        <PlaceField v-if="!full" :label="t('places.add')" :help="t('places.addHint')" empties @pick="onPick" />
        <p v-else class="text-sm" data-testid="places-full">
          {{ t('savedPlaces.full', { max: SAVED_PLACES_MAX }) }}
        </p>
        <p v-if="!kept" class="text-sm text-error" data-testid="places-not-kept">
          {{ t('places.notKept') }}
        </p>
        <p class="text-sm text-toned empty:sr-only" role="status" aria-live="polite" data-testid="places-status">
          {{ status }}
        </p>
      </div>
    </UCard>

    <div v-if="!places.length" class="flex flex-col items-center gap-3 rounded-xl border border-dashed border-default px-4 py-12 text-center" data-testid="places-empty">
      <UIcon name="i-ph-star" class="size-10 text-muted" />
      <h2 class="text-lg font-bold">
        {{ t('places.emptyTitle') }}
      </h2>
      <p class="max-w-md text-muted">
        {{ t('places.empty') }}
      </p>
      <UButton :to="localePath('/meteogram')" color="neutral" variant="outline" class="min-h-11" :label="t('places.emptyForecast')" />
    </div>

    <div v-else class="grid gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)] lg:items-start">
      <section class="flex min-w-0 flex-col gap-2" aria-labelledby="places-list-title">
        <h2 id="places-list-title" class="text-sm font-medium text-muted">
          {{ t('places.count', { count: places.length, max: SAVED_PLACES_MAX }) }}
        </h2>
        <ul class="flex flex-col gap-2">
          <li v-for="(entry, index) in places" :key="entry.id" :data-place="entry.id">
            <article tabindex="-1" class="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-xl border border-default bg-default px-3 py-2 focus:ring-2 focus:ring-primary" :aria-label="entry.name">
              <form v-if="renaming === entry.id" class="flex w-full flex-wrap items-center gap-2 py-1" @submit.prevent="endRename(entry, true)" @keydown.esc.stop="endRename(entry, false)">
                <UInput v-model="draftName" class="min-w-0 flex-1 basis-48" size="lg" :maxlength="SAVED_PLACE_NAME_MAX" :aria-label="t('savedPlaces.renameField', { name: entry.name })" />
                <UButton type="submit" class="min-h-11" :label="t('savedPlaces.renameSave')" :disabled="!draftName.trim()" />
                <UButton type="button" color="neutral" variant="outline" class="min-h-11" :label="t('savedPlaces.renameCancel')" @click="endRename(entry, false)" />
              </form>
              <template v-else>
                <div class="min-w-0 flex-[1_1_12rem]">
                  <h3 class="break-words font-bold">
                    {{ entry.name }}
                  </h3>
                  <p class="break-words text-sm text-muted">
                    {{ savedPlaceLine(entry, entry.id === defaultId, t) }}
                  </p>
                </div>
                <div class="flex grow flex-wrap items-center justify-end gap-1.5">
                  <div class="me-auto flex flex-wrap gap-1.5">
                    <UButton v-for="link in links(entry)" :key="link.key" :to="link.to" :label="link.label" color="neutral" variant="outline" class="min-h-11 px-2 sm:px-2.5" />
                  </div>
                  <UDropdownMenu :items="menuItems(entry, index)" :modal="false" :content="{ align: 'end', onCloseAutoFocus: afterMenu }">
                    <UButton type="button" color="neutral" variant="ghost" icon="i-ph-dots-three-vertical" class="min-h-11 min-w-11 justify-center" :aria-label="t('places.actions', { name: entry.name })" data-place-menu />
                  </UDropdownMenu>
                </div>
              </template>
            </article>
          </li>
        </ul>
      </section>
      <!-- the map is the region of this name; its heading is no second one -->
      <div class="min-w-0 lg:sticky lg:top-20">
        <h2 class="mb-2 text-sm font-medium text-muted">
          {{ t('places.map') }}
        </h2>
        <SavedPlacesMap :places="places" :label="t('places.map')" class="h-80 lg:h-[28rem]" @choose="focusEntry" />
      </div>
    </div>
  </div>
</template>
