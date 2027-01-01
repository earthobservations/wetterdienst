<script setup lang="ts">
import type { SavedPlaceDraft } from '~/utils/saved-places'

// The one Save control of a place (GH-4793): a star with a word, "Save place" or "Saved" (on a phone the star alone where `iconOnPhone` says so), beside the name of what the page shows. One press keeps the
// place in the reader's list (`useSavedPlaces`, in this browser only), the next takes it out, and either says so in a notice with Undo (`useSavePlace`).
// Where what is shown stands for a place the list has already (the same place, the town whose nearest station it is, the same site under another
// network's number: `standsFor`) it says "Saved" and does not offer a second entry. Nothing is offered for what cannot be a place (`draft` is null: the
// reader's own position, a point with no name, the app's own default that nobody chose).
//
// The word changes with the state, so the name of the button says it and `aria-pressed` is not used (a pressed state and a changed name are told twice by a
// screen reader, and "Saved" would not contain the visible "Save place" that the name must hold, WCAG 2.5.3). The description says what a press does.
// It works where the browser keeps nothing: the list is then the visit's, and the notice says so.
const props = defineProps<{
  /** What is shown, as a place that could be saved: null where nothing can be (the control is then not drawn) */
  draft: SavedPlaceDraft | null
  /** The name the control and its notice use where the entry has another (a renamed one is told by its own name): the draft's name */
  name?: string
  /** On a phone the star alone, for a line that has no room for the word; its name stays the button's */
  iconOnPhone?: boolean
}>()

const { t } = useI18n()
const saved = useSavedPlaces()
const { toggle } = useSavePlace()

/** The entry that keeps what is shown, if the list has it */
const held = computed(() => props.draft ? saved.find(props.draft) : undefined)
const shownName = computed(() => held.value?.name ?? props.name ?? props.draft?.name ?? '')
const button = ref<{ $el: HTMLElement } | null>(null)
const descriptionId = useId()

function press() {
  if (!props.draft)
    return
  toggle(props.draft, () => button.value?.$el.focus())
}
</script>

<template>
  <span v-if="draft" class="save-place" data-print="hide">
    <UButton
      ref="button"
      type="button"
      color="neutral"
      :variant="held ? 'soft' : 'outline'"
      size="md"
      class="min-h-11 min-w-11"
      :icon="held ? 'i-ph-star-fill' : 'i-ph-star'"
      :label="held ? t('savedPlaces.savedPlace') : t('savedPlaces.savePlace')"
      :aria-label="held ? t('savedPlaces.savedName', { name: shownName }) : t('savedPlaces.saveName', { name: shownName })"
      :aria-describedby="descriptionId"
      :data-saved="held ? 'true' : 'false'"
      :ui="iconOnPhone ? { label: 'max-sm:hidden', base: 'justify-center' } : undefined"
      data-testid="save-place"
      @click="press"
    />
    <span :id="descriptionId" class="sr-only">{{ held ? t('savedPlaces.savedHint') : t('savedPlaces.saveHint') }}</span>
  </span>
</template>
