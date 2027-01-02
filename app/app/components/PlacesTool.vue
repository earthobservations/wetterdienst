<script setup lang="ts">
import type { PlaceMatch } from '#shared/utils/places'
import type { SavedPlace } from '~/utils/saved-places'
import PlaceField from '~/components/PlaceField.vue'
import { draftOfTown, originOf, SAVED_PLACE_NAME_MAX, SAVED_PLACES_MAX, savedPlaceLine } from '~/utils/saved-places'
import { savedPlaceLink } from '~/utils/station-hits'
import { inWarningBox } from '~/utils/warnings'

// "My places" (GH-4793, local draft): the saved places on one page, to add, rename, reorder, remove and see on a map
const SavedPlacesMap = defineAsyncComponent(() => import('~/components/SavedPlacesMap.vue'))

const { t } = useI18n()
const localePath = useAppLocalePath()
const { places, full, defaultId, add, find, rename, move, setDefault } = useSavedPlaces()
const { removeEntry } = useSavePlace()

const status = ref('')
const list = useTemplateRef<HTMLElement>('list')

function row(id: string, action: string) {
  return list.value?.querySelector<HTMLElement>(`[data-place="${CSS.escape(id)}"] [data-action="${action}"]`)
}

function onPick(place: PlaceMatch) {
  const draft = draftOfTown(place)
  if (!draft)
    return
  const held = find(draft)
  if (held) {
    status.value = t('places.already', { name: held.name })
    return
  }
  const { result, entry } = add(draft)
  status.value = result === 'saved' ? t('savedPlaces.saved', { name: entry!.name }) : t('savedPlaces.full', { max: SAVED_PLACES_MAX })
}

const renaming = ref<string | null>(null)
const draftName = ref('')
async function startRename(entry: SavedPlace) {
  renaming.value = entry.id
  draftName.value = entry.name
  await nextTick()
  list.value?.querySelector<HTMLInputElement>('input[data-rename]')?.select()
}
async function endRename(entry: SavedPlace, keep: boolean) {
  if (keep && !rename(entry.id, draftName.value))
    return
  renaming.value = null
  await nextTick()
  row(entry.id, 'rename')?.focus()
}

async function moveEntry(entry: SavedPlace, step: -1 | 1) {
  move(entry.id, step)
  status.value = t('savedPlaces.moved', { name: entry.name, position: places.value.findIndex(one => one.id === entry.id) + 1, total: places.value.length })
  await nextTick()
  const pressed = row(entry.id, step === -1 ? 'up' : 'down') as HTMLButtonElement | null | undefined
  if (pressed && !pressed.disabled)
    pressed.focus()
  else
    row(entry.id, step === -1 ? 'down' : 'up')?.focus()
}

async function remove(entry: SavedPlace) {
  const index = places.value.findIndex(one => one.id === entry.id)
  // an Undo from the keyboard gives the focus to the entry that is back
  removeEntry(entry, () => void nextTick(() => row(entry.id, 'remove')?.focus()))
  await nextTick()
  const next = places.value[Math.min(index, places.value.length - 1)]
  if (next)
    row(next.id, 'remove')?.focus()
  else
    document.querySelector<HTMLInputElement>('[data-testid="places-add"] input')?.focus()
}

function links(entry: SavedPlace) {
  const forecast = entry.station?.network === 'mosmix'
    ? { path: '/meteogram', query: { station: entry.station.id } }
    : { path: '/meteogram', query: { lat: String(entry.latitude), lon: String(entry.longitude), placeName: originOf(entry), ...(entry.region ? { placeRegion: entry.region } : {}) } }
  const map = savedPlaceLink(entry)
  return [
    { key: 'forecast', label: t('nav.meteogram'), icon: 'i-ph-sun', to: localePath(forecast) },
    { key: 'map', label: t('nav.map'), icon: 'i-ph-map-trifold', to: localePath(map) },
    // DWD warns for Germany alone
    ...(inWarningBox(entry) ? [{ key: 'warnings', label: t('places.warnings'), icon: 'i-ph-warning', to: `${localePath(map)}&warnings=1` }] : []),
  ]
}

async function focusEntry(id: string) {
  row(id, 'rename')?.focus()
  row(id, 'rename')?.scrollIntoView({ block: 'center' })
}
</script>

<template>
  <div class="page-body flex flex-col gap-6">
    <UCard>
      <div class="flex flex-col gap-2" data-testid="places-add">
        <PlaceField v-if="!full" :label="t('places.add')" :help="t('places.addHint')" @pick="onPick" />
        <p v-else class="text-sm">
          {{ t('savedPlaces.full', { max: SAVED_PLACES_MAX }) }}
        </p>
        <p class="text-sm text-toned empty:sr-only" role="status" aria-live="polite">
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
      <section class="flex min-w-0 flex-col gap-3" aria-labelledby="places-list-title">
        <h2 id="places-list-title" class="text-sm font-medium text-muted">
          {{ t('places.count', { count: places.length, max: SAVED_PLACES_MAX }) }}
        </h2>
        <ul ref="list" class="flex flex-col gap-3">
          <li v-for="(entry, index) in places" :key="entry.id" :data-place="entry.id">
            <article class="flex flex-col gap-3 rounded-xl border border-default bg-default p-4" :aria-label="entry.name">
              <form v-if="renaming === entry.id" class="flex flex-wrap items-center gap-2" @submit.prevent="endRename(entry, true)" @keydown.esc="endRename(entry, false)">
                <UInput v-model="draftName" data-rename class="min-w-0 flex-1" :maxlength="SAVED_PLACE_NAME_MAX" :aria-label="t('savedPlaces.renameField', { name: entry.name })" />
                <UButton type="submit" class="min-h-11" :label="t('savedPlaces.renameSave')" :disabled="!draftName.trim()" />
                <UButton type="button" color="neutral" variant="outline" class="min-h-11" :label="t('savedPlaces.renameCancel')" @click="endRename(entry, false)" />
              </form>
              <template v-else>
                <div class="flex items-start gap-2">
                  <div class="min-w-0 flex-1">
                    <h3 class="break-words text-lg font-bold">
                      {{ entry.name }}
                    </h3>
                    <p class="break-words text-sm text-muted">
                      {{ savedPlaceLine(entry, false, t) }}
                    </p>
                  </div>
                  <UButton color="neutral" variant="ghost" class="min-h-11 min-w-11 justify-center" icon="i-ph-caret-up" :disabled="index === 0" :aria-label="t('savedPlaces.moveUp', { name: entry.name })" data-action="up" @click="moveEntry(entry, -1)" />
                  <UButton color="neutral" variant="ghost" class="min-h-11 min-w-11 justify-center" icon="i-ph-caret-down" :disabled="index === places.length - 1" :aria-label="t('savedPlaces.moveDown', { name: entry.name })" data-action="down" @click="moveEntry(entry, 1)" />
                </div>
                <div class="flex flex-wrap gap-2">
                  <UButton v-for="link in links(entry)" :key="link.key" :to="link.to" :icon="link.icon" :label="link.label" color="neutral" variant="outline" class="min-h-11" />
                </div>
                <div class="flex flex-wrap items-center gap-x-2 border-t border-default pt-2">
                  <label class="me-auto flex min-h-11 items-center gap-2 text-sm">
                    <input type="radio" name="places-default" class="size-4 accent-(--ui-primary)" :checked="entry.id === defaultId" @change="setDefault(entry.id)">
                    {{ t('places.startHere') }}
                  </label>
                  <UButton color="neutral" variant="ghost" class="min-h-11" icon="i-ph-pencil-simple" :label="t('places.rename')" :aria-label="t('savedPlaces.rename', { name: entry.name })" data-action="rename" @click="startRename(entry)" />
                  <UButton color="neutral" variant="ghost" class="min-h-11" icon="i-ph-trash" :label="t('places.remove')" :aria-label="t('savedPlaces.remove', { name: entry.name })" data-action="remove" @click="remove(entry)" />
                </div>
              </template>
            </article>
          </li>
        </ul>
      </section>
      <section class="min-w-0 lg:sticky lg:top-20" aria-labelledby="places-map-title">
        <h2 id="places-map-title" class="mb-3 text-sm font-medium text-muted">
          {{ t('places.map') }}
        </h2>
        <SavedPlacesMap :places="places" :label="t('places.map')" class="h-80 lg:h-[28rem]" @choose="focusEntry" />
      </section>
    </div>
  </div>
</template>
