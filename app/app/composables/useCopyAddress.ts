import { h } from 'vue'

/**
 * Copies an address to the clipboard and tells it by a toast (GH-4786): the link of the view (`ShareView`) and the address of a tool's picture
 * (the tools that have one, `utils/share.ts`). Called in a component's setup: the toast of a copy that failed goes with that component.
 */
export function useCopyAddress() {
  const { t } = useI18n()
  const route = useRoute()
  const toast = useToast()
  const addition = useShareAddition()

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
  return async function copy(text: string, what: 'link' | 'image') {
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
    const linkHint = position ? 'share.linkCopiedPosition' : addition.value?.holdsPlace?.() ? 'share.linkCopiedPlace' : 'share.linkCopiedHint'
    toast.add({
      title: t(what === 'link' ? 'share.linkCopied' : 'share.imageCopied'),
      description: t(what === 'image' ? 'share.imageCopiedHint' : linkHint),
      color: 'success',
    })
  }
}
