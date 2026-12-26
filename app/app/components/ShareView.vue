<script setup lang="ts">
// The Share control of a tool (GH-4786), in the head of the page beside "About" (`PageHeader`, the one place every tool has): it hands on the view as it is
// on the screen. What it hands on is the address of the page, which a tool keeps in step with its view (a view the address does not hold is no view
// this control is on: the Radar and the Query have none), with what the tool says it adds on the press (`useShareAddition`). One press, the same in every
// tool (GH-5128): with a mouse the link is copied; on a touch screen, where the share sheet is how a link is sent, the device's sheet is opened
// (`navigator.share`), and the link is copied where the device has none. The address of a tool's picture is not here: it is with the tool.
const props = defineProps<{
  /** The narrow layout's button: the icon alone, in the row of the title beside the ⓘ */
  icon?: boolean
}>()

const { t } = useI18n()
const route = useRoute()
const router = useRouter()
const toast = useToast()
const addition = useShareAddition()
const copy = useCopyAddress()

// a touch screen is the primary pointer: a phone or a tablet, whose sheet has "Copy" in it, as a mouse's does not always
const touch = useHydratedMediaQuery('(pointer: coarse)')

/** The link as it is now: this page's address and what the tool adds, from the origin of the page, in the language of the page */
function linkNow(): string {
  const added = addition.value?.query?.() ?? {}
  const { href } = router.resolve({ path: route.path, query: { ...route.query, ...added }, hash: route.hash })
  return new URL(href, window.location.origin).href
}

/** The device's share sheet. Closing it is no failure; one that cannot be opened leaves the link on the clipboard instead */
async function shareLink(url: string) {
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

function press() {
  const url = linkNow()
  return touch.value && typeof navigator.share === 'function' ? shareLink(url) : copy(url, 'link')
}

const buttonProps = computed(() => props.icon
  ? { 'icon': 'i-ph-share-network', 'color': 'neutral', 'variant': 'ghost', 'class': 'page-info', 'aria-label': t('share.button'), 'title': t('share.button') } as const
  : { icon: 'i-ph-share-network', label: t('share.button'), color: 'neutral', variant: 'outline' } as const)
</script>

<template>
  <UButton
    v-bind="buttonProps"
    type="button"
    data-print="hide"
    data-testid="share-button"
    @click="press()"
  />
</template>
