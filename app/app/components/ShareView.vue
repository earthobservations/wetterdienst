<script setup lang="ts">
import type { DropdownMenuItem } from '@nuxt/ui'
import { h } from 'vue'
import { SHARE_IMAGE_TOOLS, shareImage } from '~/utils/share'

// The Share control of a tool (GH-4786), in the head of the page beside "About" (`PageHeader`, the one place every tool has): it hands on the view as it is
// on the screen. What it copies is the address of the page, which a tool keeps in step with its view (a view the address does not hold is no view
// this control is on: the Radar and the Query have none), with what the tool says it adds on the press (`useShareAddition`). Where the device has a
// share sheet (`navigator.share`: phones, and Chrome, Safari and Edge on the desktop) it is offered, and on a touch screen, where the sheet is how
// a link is sent, it is the button's own act; with a mouse the link is copied first and the sheet is one choice more. Where the tool has a picture
// of the view (`utils/share.ts`) its address is offered too. With one thing to do, the button does it; with more, the button opens the list.
const props = defineProps<{
  /** The narrow layout's button: the icon alone, in the row of the title beside the ⓘ */
  icon?: boolean
}>()

const { t, locale } = useI18n()
const route = useRoute()
const router = useRouter()
const toast = useToast()
const pagePath = usePagePath()
const addition = useShareAddition()

// the share sheet is the device's: asked once the browser has the page, so that the server's page and the first render of the browser agree (the button
// is the same in both) and the list gains its item after it
const canShare = ref(false)
onMounted(() => {
  canShare.value = typeof navigator.share === 'function'
})
// a touch screen is the primary pointer: a phone or a tablet, whose sheet has "Copy" in it, as a mouse's does not always
const touch = useHydratedMediaQuery('(pointer: coarse)')

const imageTool = computed(() => SHARE_IMAGE_TOOLS[pagePath.value])
// the picture is offered once what it shows is on the screen (the tool says so, `imageShown`): the Map's badge needs only the place in the address
const image = computed(() => imageTool.value && (imageTool.value === 'map' || addition.value?.imageShown?.()) ? shareImage(imageTool.value, route.query, locale.value) : null)

/** The link as it is now: this page's address and what the tool adds, from the origin of the page, in the language of the page */
function linkNow(): string {
  const added = addition.value?.query?.() ?? {}
  const { href } = router.resolve({ path: route.path, query: { ...route.query, ...added }, hash: route.hash })
  return new URL(href, window.location.origin).href
}

// The toast of a copy that failed stays until it is closed and shows the address, which may hold the reader's position: it goes with the page it was made on, and with the
// position it holds
let failed: { id: string | number } | undefined
function forgetFailed() {
  if (failed)
    toast.remove(failed.id)
  failed = undefined
}
watch(() => [route.path, addition.value?.ownPosition?.() ?? false], forgetFailed)
let gone = false
onBeforeUnmount(() => {
  gone = true
  forgetFailed()
})

/** What was copied, told by the toast (announced as the app's other copies are) */
async function copy(text: string, what: 'link' | 'image') {
  // a toast of an earlier failed copy is taken back: a link may hold the position, and one toast is the only place of it
  forgetFailed()
  try {
    await navigator.clipboard.writeText(text)
  }
  catch {
    if (gone)
      return
    // no clipboard (a page that is not a secure context, a refusal): the address is shown, so that it can be copied by hand
    // the toast stays until it is closed, and the address in it can be selected with the mouse: a drag along it is not the toast's swipe, which would close it (the
    // toast is the only place the address, a picture's or a link with the position, is)
    failed = toast.add({
      title: t(what === 'link' ? 'share.linkNotCopied' : 'share.imageNotCopied'),
      description: h('span', { class: 'select-text break-all', onPointerdown: (event: Event) => event.stopPropagation() }, text),
      color: 'error',
      duration: 0,
    })
    return
  }
  const position = what === 'link' && addition.value?.ownPosition?.()
  toast.add({
    title: t(what === 'link' ? 'share.linkCopied' : 'share.imageCopied'),
    description: t(what === 'image' ? 'share.imageCopiedHint' : position ? 'share.linkCopiedPosition' : 'share.linkCopiedHint'),
    color: 'success',
  })
}

function copyLink() {
  return copy(linkNow(), 'link')
}

function copyImage() {
  if (image.value)
    return copy(new URL(image.value.path, window.location.origin).href, 'image')
}

/** The device's share sheet. Closing it is no failure; one that cannot be opened leaves the link on the clipboard instead */
async function shareLink() {
  const url = linkNow()
  // the sheet takes the screen, so what the link holds is said as it opens (the toast is not behind it where the page stays in view): nobody sends the position of "Use my location" without knowing
  if (addition.value?.ownPosition?.())
    toast.add({ title: t('share.sharingPosition'), color: 'info' })
  try {
    await navigator.share({ title: document.title, url })
  }
  catch (error) {
    // a closed sheet is no failure; nor is a press while one is open (`InvalidStateError`), which must not put the link on the clipboard under the sheet
    if (!(error instanceof DOMException && (error.name === 'AbortError' || error.name === 'InvalidStateError')))
      await copy(url, 'link')
  }
}

// the list: what there is to do, in the order of what is most wanted
const items = computed<DropdownMenuItem[]>(() => [
  { label: t('share.copyLink'), icon: 'i-ph-link', onSelect: () => void copyLink() },
  ...(canShare.value ? [{ label: t('share.shareVia'), icon: 'i-ph-share-network', onSelect: () => void shareLink() }] : []),
  ...(image.value ? [{ label: t('share.copyImage'), icon: 'i-ph-image', onSelect: () => void copyImage() }] : []),
])
/** One thing to do: the button does it. A tool that has a picture keeps its list (of one item, until the picture is on the screen), so that the control does not change under a reader's focus */
const single = computed(() => items.value.length === 1 && !imageTool.value)
/** The sheet is the act of a touch screen's button where the tool has no picture to choose; nothing else is a second choice then */
const sheetOnly = computed(() => canShare.value && touch.value && !imageTool.value)
const direct = computed(() => sheetOnly.value ? shareLink : copyLink)
const directLabel = computed(() => t('share.button'))
const buttonProps = computed(() => props.icon
  ? { 'icon': 'i-ph-share-network', 'color': 'neutral', 'variant': 'ghost', 'class': 'page-info', 'aria-label': directLabel.value, 'title': directLabel.value } as const
  : { icon: 'i-ph-share-network', label: directLabel.value, color: 'neutral', variant: 'outline' } as const)
</script>

<template>
  <UButton
    v-if="single || sheetOnly"
    v-bind="buttonProps"
    type="button"
    data-print="hide"
    data-testid="share-button"
    @click="direct()"
  />
  <UDropdownMenu v-else :items="items" :modal="false" :content="{ align: 'end' }" :ui="{ content: 'min-w-48' }">
    <UButton
      v-bind="buttonProps"
      type="button"
      data-print="hide"
      data-testid="share-button"
      :trailing-icon="icon ? undefined : 'i-ph-caret-down'"
      aria-haspopup="menu"
    />
  </UDropdownMenu>
</template>
