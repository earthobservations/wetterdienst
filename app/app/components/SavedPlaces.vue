<script setup lang="ts">
import type { DropdownMenuItem } from '@nuxt/ui'
import type { SavedPlace } from '~/utils/saved-places'
import { SAVED_PLACE_NAME_MAX, SAVED_PLACES_MAX, savedPlaceLine } from '~/utils/saved-places'

// The reader's saved places (GH-4618) as a dropdown over the choice of a place or station, in the station picker of the tools
// that have one: the list of towns and stations the reader kept (`useSavedPlaces`, at most ten, in the
// browser only) to choose from, and a panel to rename, reorder, make the default and remove entries (a removal with Undo). It
// only chooses and manages (GH-4793): a place is kept with the Save control beside the name of what is shown (`SavePlace`), and
// the dropdown is not there while the list is empty. What choosing an entry does is the page's (`choose`): a station of the
// page's own network is picked as it is, any other entry has its position used for the page's own nearest station.
//
// In "Ask the weather" only the panel is here (`panelOnly`): its place dialog lists the entries (AppCommandPalette.vue) and has the "Manage" that asks for it.
//
// The panel is a disclosure that follows its button in the tab order (not a popover or a dialog), as the stored
// position's control is. Everything it says is in a polite status that is in the tree from the start. A full list that a
// Save control found asks it to open (`useSavedPlacesManager`).
const props = defineProps<{
  /** The panel alone, without the dropdown and its buttons: "Ask the weather" chooses in its place dialog, which also asks for the panel (GH-5325) */
  panelOnly?: boolean
}>()
const emit = defineEmits<{
  /** An entry was chosen in the dropdown */
  choose: [entry: SavedPlace]
  /** The panel was closed by its button or Escape */
  closed: []
}>()

const { t } = useI18n()
const localePath = useAppLocalePath()
const { places, defaultId, rename, move, setDefault } = useSavedPlaces()
const { removeEntry: removeWithUndo } = useSavePlace()
const manager = useSavedPlacesManager()

const status = ref('')
const manageOpen = ref(false)
// what was said of an edit is over when the reader goes on to choose a place elsewhere: "Ask the weather" says so (GH-5330)
defineExpose({
  clearStatus: () => {
    status.value = ''
  },
})
const panelId = useId()
const manageButton = ref<{ $el: HTMLElement } | null>(null)
const root = ref<HTMLElement | null>(null)
const panel = ref<HTMLElement | null>(null)

function describe(entry: SavedPlace): string {
  return savedPlaceLine(entry, entry.id === defaultId.value, t)
}

const menuItems = computed<DropdownMenuItem[][]>(() => [
  places.value.map(entry => ({
    label: entry.name,
    description: describe(entry),
    icon: entry.kind === 'station' ? 'i-ph-broadcast' : 'i-ph-map-pin',
    onSelect: () => {
      status.value = ''
      emit('choose', entry)
    },
  })),
  [{
    label: t('places.all'),
    icon: 'i-ph-star',
    to: localePath('/places'),
  }, {
    label: t('savedPlaces.manage'),
    icon: 'i-ph-pencil-simple',
    onSelect: () => {
      manageOpen.value = true
    },
  }],
])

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
  // taken out by another tab, unheard until this press: there is nothing to say of its place
  if (index < 0)
    return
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

/** The entry the status has named the default: what it says is taken back when another becomes it elsewhere (the place dialog, another tab) */
let saidDefault: string | null = null
watch(defaultId, (id) => {
  if (saidDefault && id !== saidDefault) {
    saidDefault = null
    status.value = ''
  }
})

function makeDefault(entry: SavedPlace) {
  // the default already: nothing changes, so nothing is announced
  if (entry.id === defaultId.value)
    return
  setDefault(entry.id)
  // taken out by another tab, unheard until this press: it is no default, and nothing is said of it
  if (defaultId.value !== entry.id)
    return
  saidDefault = entry.id
  status.value = t('savedPlaces.nowDefault', { name: entry.name })
}

/**
 * A removed entry takes the focus with it: it goes to the entry that took its place, else to the one before, else (the last one) to the page's Save control or the first control of the place that holds the list.
 * The removal is told by the notice with its Undo (`useSavePlace`), which a screen reader hears, so the panel's own status says nothing of it.
 */
async function removeEntry(entry: SavedPlace) {
  const index = places.value.findIndex(one => one.id === entry.id)
  // where the focus can go if this is the last entry and this component goes with it: the place that holds it
  const host = root.value?.parentElement ?? null
  removeWithUndo(entry, () => void focusRestored(entry.id, host))
  status.value = ''
  await nextTick()
  const rows = [...(root.value?.querySelectorAll<HTMLElement>('[data-saved-row]') ?? [])]
  const target = rows[Math.min(index, rows.length - 1)]?.querySelector<HTMLElement>('[data-saved-action="remove"]')
  if (target) {
    target.focus()
  }
  else {
    // the last entry went, and the panel, its button and the dropdown with it
    manageOpen.value = false
    focusOutside(host)
  }
}

/** Gives an element the focus and says whether it took it: one that is hidden (a folded side of the comparison) does not */
function takesFocus(element: HTMLElement | null | undefined): boolean {
  element?.focus()
  return !!element && document.activeElement === element
}

/**
 * Where the focus goes where this list is not there to take it: the page's Save control where there is one (it is the way to put the place back), else the first
 * control of the place that holds the list (the picker's toggle, Ask the weather's place), else one that is shown round a place that is folded away (the
 * comparison's "Change"), never the body
 */
function focusOutside(host: HTMLElement | null) {
  // round the list: the tool's own (on the comparison each side has one), found from the list outwards
  const scopes: HTMLElement[] = []
  for (let scope = host; scope; scope = scope.parentElement) {
    // not beyond the place that holds the lists of two tools (the comparison's sides): the other one's controls are not this one's
    if (scope.querySelectorAll('[data-testid="station-picker"]').length > 1)
      break
    scopes.push(scope)
  }
  for (const scope of scopes) {
    if (takesFocus(scope.querySelector<HTMLElement>('[data-testid="save-place"]')))
      return
  }
  // else the picker's own choice (the checked radio of its toggle) or its first control that is in the tab order
  if (takesFocus(host?.querySelector<HTMLElement>('[role="radio"][aria-checked="true"]') ?? host?.querySelector<HTMLElement>('button:not([disabled]):not([tabindex="-1"]), input:not([disabled]), select:not([disabled])')))
    return
  for (const scope of scopes) {
    for (const control of scope.querySelectorAll<HTMLElement>('button:not([disabled]):not([tabindex="-1"])')) {
      if (takesFocus(control))
        return
    }
  }
}

/** An Undo that came from the keyboard took the focused button of the notice with it: the focus goes to the entry that is back, else to the button of the panel, else outside */
async function focusRestored(id: string, host: HTMLElement | null) {
  await nextTick()
  const row = root.value?.querySelector<HTMLElement>(`[data-saved-row="${CSS.escape(id)}"] [data-saved-action="remove"]`)
  const target = row ?? (manageButton.value?.$el as HTMLElement | undefined)
  target?.focus()
  // a list that has been folded away since takes no focus (the Forecast's picker, GH-4877)
  if (!target || document.activeElement !== target)
    focusOutside(host)
}

function closePanel() {
  manageOpen.value = false
  renaming.value = null
  manageButton.value?.$el.focus()
  // with no dropdown, whose next choice clears it, what was said of an edit would stay on the page
  if (props.panelOnly)
    status.value = ''
  emit('closed')
}

// the panel closes where the last entry is removed, and where the list has none to manage
watch(() => places.value.length, (count) => {
  if (!count)
    manageOpen.value = false
})

// a Save control that found the list full asks for the panel (GH-4793): it opens, and the focus goes to it
async function openRequested() {
  if (!manager.requested.value)
    return
  // a list that has been emptied meanwhile (another tab) has no panel, and the request is over: it must not open on a later page
  manager.requested.value = false
  if (!places.value.length)
    return
  manageOpen.value = true
  await nextTick()
  panel.value?.focus()
}
onMounted(() => {
  manager.hosts.value++
  void openRequested()
})
onBeforeUnmount(() => {
  manager.hosts.value--
})
watch(manager.requested, openRequested)
</script>

<template>
  <!-- not there while the list is empty (GH-4793): the Save control is where a place is kept, and a dropdown of none is no use -->
  <div v-if="places.length" ref="root" class="flex flex-col gap-2" data-testid="saved-places" data-print="hide">
    <div v-if="!panelOnly" class="flex flex-wrap items-center gap-2">
      <UDropdownMenu :items="menuItems" :modal="false" :content="{ align: 'start' }" :ui="{ content: 'min-w-64 max-w-[calc(100vw-2rem)]' }">
        <UButton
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
      ref="panel"
      tabindex="-1"
      class="flex flex-col gap-2 rounded-lg border border-default p-3"
      :class="panelOnly ? 'mt-3' : ''"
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

    <!-- in the tree from the start, so that what fills it is announced; a removal is told by its notice (`useSavePlace`) -->
    <p class="text-sm text-toned empty:sr-only" role="status" aria-live="polite" data-testid="saved-places-status">
      {{ status }}
    </p>
  </div>
</template>
