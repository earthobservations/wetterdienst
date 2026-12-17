import type { RemovedPlace } from '~/composables/useSavedPlaces'
import type { SavedPlace, SavedPlaceDraft } from '~/utils/saved-places'
import { SAVED_PLACES_MAX, standsFor } from '~/utils/saved-places'

/**
 * The toast of the saved places: one at a time, the latest replacing the one before (an Undo is of the last change). A toast that is closed is dropped by the toaster
 * 200 ms later, and a change that is merged into it in between would lose its notice with it: it has a toast of its own then, with a new id
 */
let toastId = ''
let toastCount = 0
/** Which of the two durations the next change takes (see `show`) */
let beat = 0
/** How long an Undo is offered: longer than a toast's usual five seconds, since the reader has to find it */
const UNDO_MS = 10_000
/** How long the notice of an Undo, or of a full list, stays */
const NOTICE_MS = 5_000

/**
 * Saving and removing a place with the notice every surface gives (GH-4793): a toast that says what was done, with Undo, which puts the list back as it was
 * (the place an entry had and whether it was the default included; `useSavedPlaces.restore`). One press of the Save control saves, the next removes; the
 * panel's remove button removes. A full list is told in words, with the way to manage it, and nothing is dropped.
 *
 * `focusBack` is where the focus goes when Undo is used from the keyboard: the control that was pressed (the toast and its button are then replaced by the
 * notice of the undo, and a focus on a button that is gone would be lost).
 */
export function useSavePlace() {
  const { t } = useI18n()
  const toast = useToast()
  const saved = useSavedPlaces()
  const manager = useSavedPlacesManager()

  /**
   * Shows a notice in the one toast, new or in place of the one before. A toast that is merged into the one before keeps that one's close timer (the toaster
   * restarts it only where the toast's `duration` changes), so its Undo could run out a moment after it came: the duration alternates by a millisecond, which
   * restarts the timer for every change and is no difference to a reader
   */
  function show(body: Parameters<typeof toast.add>[0] & { duration: number }): string {
    const duration = body.duration + (beat++ % 2)
    if (toast.toasts.value.some(one => one.id === toastId && one.open !== false)) {
      toast.update(toastId, { ...body, duration })
    }
    else {
      toastId = `saved-places-${++toastCount}`
      toast.add({ ...body, id: toastId, duration })
    }
    return toastId
  }

  /** The notice after a change, with Undo; the note under it says where it is kept (or that it is not) */
  function offerUndo(title: string, undo: () => string, focusBack?: () => void) {
    const id = show({
      title,
      description: saved.kept.value ? t('savedPlaces.keptHere') : t('savedPlaces.notKept'),
      color: 'neutral',
      type: 'background',
      duration: UNDO_MS,
      actions: [{
        label: t('savedPlaces.undo'),
        color: 'neutral',
        variant: 'outline',
        size: 'md',
        class: 'min-h-11 min-w-11',
        closeOnClick: false,
        onClick: () => {
          const said = undo()
          // the notice of the undo takes the toast's place, without its button
          toast.update(id, { title: said, description: undefined, actions: [], duration: NOTICE_MS })
          focusBack?.()
        },
      }],
    })
  }

  /** The list is full: told in words, with the way to take an entry out */
  function tellFull() {
    show({
      title: t('savedPlaces.full', { max: SAVED_PLACES_MAX }),
      description: undefined,
      color: 'warning',
      type: 'background',
      duration: UNDO_MS,
      actions: [{
        label: t('savedPlaces.manageShort'),
        color: 'neutral',
        variant: 'outline',
        size: 'md',
        class: 'min-h-11 min-w-11',
        onClick: () => { void manager.request() },
      }],
    })
  }

  /** Keeps `draft`, or takes the entry that keeps it out; what came of it */
  function toggle(draft: SavedPlaceDraft, focusBack?: () => void): 'saved' | 'removed' | 'full' {
    const held = saved.find(draft)
    if (held) {
      // every entry that keeps the place goes (a list of an older version can hold the town and its station), so that the control does not say "Saved" after a removal
      const others = saved.places.value.filter(entry => entry.id !== held.id && standsFor(entry, draft))
      removeEntry(held, focusBack, others)
      return 'removed'
    }
    const { result, entry } = saved.add(draft)
    if (result === 'full') {
      tellFull()
      return 'full'
    }
    if (entry) {
      offerUndo(t('savedPlaces.saved', { name: entry.name }), () => {
        saved.remove(entry.id)
        return t('savedPlaces.removed', { name: entry.name })
      }, focusBack)
    }
    return 'saved'
  }

  /** Takes an entry out, with the notice and its Undo; `others` go with it, and come back with it */
  function removeEntry(entry: SavedPlace, focusBack?: () => void, others: SavedPlace[] = []): boolean {
    const removed = saved.remove(entry.id)
    if (!removed)
      return false
    const alsoRemoved = others.map(other => saved.remove(other.id)).filter((one): one is RemovedPlace => one !== null)
    offerUndo(t('savedPlaces.removed', { name: removed.entry.name }), () => {
      // the last one that went comes back first: each of them has the place it had in the list as it was when it went
      const results = [removed, ...alsoRemoved].reverse().map(one => saved.restore(one))
      return results.includes('full') ? t('savedPlaces.restoreFull', { name: removed.entry.name, max: SAVED_PLACES_MAX }) : t('savedPlaces.restored', { name: removed.entry.name })
    }, focusBack)
    return true
  }

  return { toggle, removeEntry }
}
