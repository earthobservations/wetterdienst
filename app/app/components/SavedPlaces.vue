<script setup lang="ts">
import type { DropdownMenuItem } from '@nuxt/ui'
import type { SavedPlace, SavedPlaceDraft } from '~/utils/saved-places'
import { SAVED_PLACE_NAME_MAX, SAVED_PLACES_MAX } from '~/utils/saved-places'

// The reader's saved places (GH-4618) as a dropdown over the choice of a place or station, in the station picker of every
// tool and in "Ask the weather": the list of towns and stations the reader kept (`useSavedPlaces`, at most ten, in the
// browser only), the means to save the place or the stations shown (`candidates`), and a panel to rename, reorder, make
// the default and remove entries. What choosing an entry does is the page's (`choose`): a station of the page's own
// network is picked as it is, any other entry has its position used for the page's own nearest station.
//
// The panel is a disclosure that follows its button in the tab order (not a popover or a dialog), as the stored
// position's control is. Everything it says is in a polite status that is in the tree from the start.
const props = defineProps<{
  /** The places that are shown and could be saved: the stations picked, the town chosen */
  candidates: SavedPlaceDraft[]
}>()
const emit = defineEmits<{
  /** An entry was chosen in the dropdown */
  choose: [entry: SavedPlace]
}>()

const { t } = useI18n()
const { places, full, defaultId, find, save, rename, remove, move, setDefault } = useSavedPlaces()

const status = ref('')
const manageOpen = ref(false)
const panelId = useId()
const manageButton = ref<{ $el: HTMLElement } | null>(null)
const menuButton = ref<{ $el: HTMLElement } | null>(null)
const root = ref<HTMLElement | null>(null)

/** What an entry is, in a line: a town or a station (with its network), and where it lies */
function describe(entry: SavedPlace): string {
  const kind = entry.kind === 'station' && entry.station
    ? t('savedPlaces.kindStation', { network: `${entry.station.provider}/${entry.station.network}` })
    : t('savedPlaces.kindTown')
  return [kind, entry.region, entry.id === defaultId.value ? t('savedPlaces.defaultTag') : null].filter(Boolean).join(' · ')
}

/** The candidates the list has not got yet: a place that is saved is not offered again */
const offered = computed(() => props.candidates.filter(candidate => !find(candidate)))

function saveCandidate(candidate: SavedPlaceDraft) {
  const result = save(candidate)
  status.value = result === 'saved'
    ? t('savedPlaces.saved', { name: candidate.name })
    : result === 'full'
      ? t('savedPlaces.full', { max: SAVED_PLACES_MAX })
      : t('savedPlaces.exists', { name: candidate.name })
}

const menuItems = computed<DropdownMenuItem[][]>(() => {
  const groups: DropdownMenuItem[][] = [
    places.value.length
      ? places.value.map(entry => ({
          label: entry.name,
          description: describe(entry),
          icon: entry.kind === 'station' ? 'i-ph-broadcast' : 'i-ph-map-pin',
          onSelect: () => {
            status.value = ''
            emit('choose', entry)
          },
        }))
      : [{ label: t('savedPlaces.none'), disabled: true }],
  ]
  if (offered.value.length) {
    groups.push(offered.value.map(candidate => ({
      label: t('savedPlaces.save', { name: candidate.name }),
      icon: 'i-ph-bookmark-simple',
      onSelect: () => saveCandidate(candidate),
    })))
  }
  groups.push([{
    label: t('savedPlaces.manage'),
    icon: 'i-ph-pencil-simple',
    disabled: !places.value.length,
    onSelect: () => {
      manageOpen.value = true
    },
  }])
  return groups
})

// ---- the panel -----------------------------------------------------------------------------------------------

/** The entry that is being renamed, with the text in its field */
const renaming = ref<string | null>(null)
const draftName = ref('')

async function startRename(entry: SavedPlace) {
  renaming.value = entry.id
  draftName.value = entry.name
  await nextTick()
  root.value?.querySelector<HTMLInputElement>('input[data-saved-rename]')?.select()
}

async function finishRename(entry: SavedPlace) {
  if (!rename(entry.id, draftName.value))
    return
  renaming.value = null
  status.value = t('savedPlaces.renamed', { name: draftName.value.replace(/\s+/g, ' ').trim() })
  await nextTick()
  focusRow(entry.id, 'rename')
}

async function cancelRename(entry: SavedPlace) {
  renaming.value = null
  await nextTick()
  focusRow(entry.id, 'rename')
}

/** Puts the focus on a control of an entry's row: the control a key press was made on is still there after the list is reordered, as it follows its entry */
function focusRow(id: string, action: string) {
  root.value?.querySelector<HTMLElement>(`[data-saved-row="${CSS.escape(id)}"] [data-saved-action="${action}"]`)?.focus()
}

async function moveEntry(entry: SavedPlace, step: -1 | 1) {
  move(entry.id, step)
  const index = places.value.findIndex(one => one.id === entry.id)
  status.value = t('savedPlaces.moved', { name: entry.name, position: index + 1, total: places.value.length })
  await nextTick()
  // at the end of the list the control that was pressed is disabled: the other one takes the focus
  const wanted = step === -1 ? 'up' : 'down'
  const target = root.value?.querySelector<HTMLButtonElement>(`[data-saved-row="${CSS.escape(entry.id)}"] [data-saved-action="${wanted}"]`)
  if (target && !target.disabled)
    target.focus()
  else
    focusRow(entry.id, step === -1 ? 'down' : 'up')
}

function makeDefault(entry: SavedPlace) {
  // the default already: nothing changes, so nothing is announced
  if (entry.id === defaultId.value)
    return
  setDefault(entry.id)
  status.value = t('savedPlaces.nowDefault', { name: entry.name })
}

/** A removed entry takes the focus with it: it goes to the entry that took its place, else to the one before, else to the button of the panel */
async function removeEntry(entry: SavedPlace) {
  const index = places.value.findIndex(one => one.id === entry.id)
  remove(entry.id)
  status.value = t('savedPlaces.removed', { name: entry.name })
  await nextTick()
  const rows = [...(root.value?.querySelectorAll<HTMLElement>('[data-saved-row]') ?? [])]
  const target = rows[Math.min(index, rows.length - 1)]?.querySelector<HTMLElement>('[data-saved-action="remove"]')
  if (target) {
    target.focus()
  }
  else {
    // the last entry went and the panel with it, and the button of the panel too: the dropdown's button is what remains
    manageOpen.value = false
    menuButton.value?.$el.focus()
  }
}

function closePanel() {
  manageOpen.value = false
  renaming.value = null
  manageButton.value?.$el.focus()
}

// the panel closes where the last entry is removed, and where the list has none to manage
watch(() => places.value.length, (count) => {
  if (!count)
    manageOpen.value = false
})
</script>

<template>
  <div ref="root" class="flex flex-col gap-2" data-testid="saved-places" data-print="hide">
    <div class="flex flex-wrap items-center gap-2">
      <UDropdownMenu :items="menuItems" :modal="false" :content="{ align: 'start' }" :ui="{ content: 'min-w-64 max-w-[calc(100vw-2rem)]' }">
        <UButton
          ref="menuButton"
          type="button"
          color="neutral"
          variant="outline"
          size="md"
          icon="i-ph-bookmarks-simple"
          trailing-icon="i-ph-caret-down"
          :label="t('savedPlaces.button', { count: places.length })"
          data-testid="saved-places-button"
        />
      </UDropdownMenu>
      <UButton
        v-if="places.length"
        ref="manageButton"
        type="button"
        color="neutral"
        variant="ghost"
        size="md"
        icon="i-ph-sliders-horizontal"
        :label="t('savedPlaces.manageShort')"
        :aria-expanded="manageOpen"
        :aria-controls="manageOpen ? panelId : undefined"
        data-testid="saved-places-manage"
        @click="manageOpen = !manageOpen"
      />
    </div>

    <!-- a disclosure, not a popover: its controls follow the button in the tab order; Escape closes it with the focus back on the button -->
    <section
      v-if="manageOpen && places.length"
      :id="panelId"
      class="flex flex-col gap-2 rounded-lg border border-default p-3"
      :aria-label="t('savedPlaces.manageTitle')"
      data-testid="saved-places-panel"
      @keydown.esc.stop="closePanel"
    >
      <p class="text-sm text-muted">
        {{ t('savedPlaces.manageHint', { max: SAVED_PLACES_MAX }) }}
      </p>
      <ul class="flex flex-col divide-y divide-default" :aria-label="t('savedPlaces.listLabel')">
        <li v-for="(entry, index) in places" :key="entry.id" class="flex flex-col gap-2 py-2" :data-saved-row="entry.id">
          <template v-if="renaming === entry.id">
            <form class="flex flex-wrap items-center gap-2" @submit.prevent="finishRename(entry)" @keydown.esc.stop="cancelRename(entry)">
              <UInput
                v-model="draftName"
                data-saved-rename
                class="min-w-0 flex-1"
                :maxlength="SAVED_PLACE_NAME_MAX"
                :aria-label="t('savedPlaces.renameField', { name: entry.name })"
              />
              <UButton type="submit" size="md" color="primary" variant="solid" :label="t('savedPlaces.renameSave')" :disabled="!draftName.trim()" />
              <UButton type="button" size="md" color="neutral" variant="outline" :label="t('savedPlaces.renameCancel')" @click="cancelRename(entry)" />
            </form>
          </template>
          <template v-else>
            <div class="min-w-0">
              <span class="break-words font-medium">{{ entry.name }}</span>
              <span class="block break-words text-sm text-muted">{{ describe(entry) }}</span>
            </div>
            <div class="flex flex-wrap items-center gap-1" role="group" :aria-label="t('savedPlaces.rowLabel', { name: entry.name })">
              <UButton
                type="button"
                size="md"
                color="neutral"
                variant="ghost"
                icon="i-ph-caret-up"
                :disabled="index === 0"
                :aria-label="t('savedPlaces.moveUp', { name: entry.name })"
                data-saved-action="up"
                @click="moveEntry(entry, -1)"
              />
              <UButton
                type="button"
                size="md"
                color="neutral"
                variant="ghost"
                icon="i-ph-caret-down"
                :disabled="index === places.length - 1"
                :aria-label="t('savedPlaces.moveDown', { name: entry.name })"
                data-saved-action="down"
                @click="moveEntry(entry, 1)"
              />
              <UButton
                type="button"
                size="md"
                color="neutral"
                variant="ghost"
                :icon="entry.id === defaultId ? 'i-ph-star-fill' : 'i-ph-star'"
                :aria-label="entry.id === defaultId ? t('savedPlaces.isDefault', { name: entry.name }) : t('savedPlaces.makeDefault', { name: entry.name })"
                :aria-pressed="entry.id === defaultId"
                data-saved-action="default"
                @click="makeDefault(entry)"
              />
              <UButton
                type="button"
                size="md"
                color="neutral"
                variant="ghost"
                icon="i-ph-pencil-simple"
                :aria-label="t('savedPlaces.rename', { name: entry.name })"
                data-saved-action="rename"
                @click="startRename(entry)"
              />
              <UButton
                type="button"
                size="md"
                color="neutral"
                variant="ghost"
                icon="i-ph-trash"
                :aria-label="t('savedPlaces.remove', { name: entry.name })"
                data-saved-action="remove"
                @click="removeEntry(entry)"
              />
            </div>
          </template>
        </li>
      </ul>
      <div>
        <UButton type="button" size="md" color="neutral" variant="outline" :label="t('savedPlaces.close')" data-testid="saved-places-close" @click="closePanel" />
      </div>
    </section>

    <!-- in the tree from the start, so that what fills it is announced; a full list is told here, in words, never by an entry that went -->
    <p class="text-sm text-toned empty:sr-only" role="status" aria-live="polite" data-testid="saved-places-status">
      {{ status }}
    </p>
    <p v-if="full && offered.length && !status" class="text-xs text-muted" data-testid="saved-places-full-note">
      {{ t('savedPlaces.full', { max: SAVED_PLACES_MAX }) }}
    </p>
  </div>
</template>
