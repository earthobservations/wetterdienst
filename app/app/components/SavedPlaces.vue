<script setup lang="ts">
import type { DropdownMenuItem } from '@nuxt/ui'
import type { SavedPlace } from '~/utils/saved-places'
import { savedPlaceLine } from '~/utils/saved-places'
import { PLACES } from '~/utils/sections'

// The reader's saved places (GH-4618) as a dropdown over the choice of a place or station, in the station picker of the tools
// that have one: the towns and stations the reader kept (`useSavedPlaces`, at most ten, in the browser only) to choose from,
// and below them the link to "My places" (GH-4793), where they are added, renamed, reordered and removed. A place is kept with
// the Save control beside the name of what is shown (`SavePlace`), and the dropdown is not there while the list is empty. What
// choosing an entry does is the page's (`choose`): a station of the page's own network is picked as it is, any other entry has
// its position used for the page's own nearest station.
const emit = defineEmits<{
  /** An entry was chosen in the dropdown */
  choose: [entry: SavedPlace]
}>()

const { t } = useI18n()
const localePath = useAppLocalePath()
const { places, defaultId } = useSavedPlaces()

const menuItems = computed<DropdownMenuItem[][]>(() => [
  places.value.map(entry => ({
    label: entry.name,
    description: savedPlaceLine(entry, entry.id === defaultId.value, t),
    icon: entry.kind === 'station' ? 'i-ph-broadcast' : 'i-ph-map-pin',
    onSelect: () => emit('choose', entry),
  })),
  [{
    label: t(PLACES.label),
    icon: 'i-ph-star',
    to: localePath(PLACES.to),
  }],
])
</script>

<template>
  <!-- not there while the list is empty (GH-4793): the Save control is where a place is kept, and a dropdown of none is no use -->
  <div v-if="places.length" class="flex flex-wrap items-center gap-2" data-testid="saved-places" data-print="hide">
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
  </div>
</template>
