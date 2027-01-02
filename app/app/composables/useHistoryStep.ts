/**
 * Whether a step of the browser's history (Back, Forward) is on its way (GH-5483): the browser is at the entry arrived at, and the router's route is still the one
 * being left. An address that a tool writes then replaces the entry arrived at with the view being left, and the step is lost. Nothing is to be written while this says so.
 */
export function useHistoryStep(): () => boolean {
  const router = useRouter()
  let stepping = false
  const stopListening = router.options.history.listen(() => {
    stepping = true
  })
  const stopAfter = router.afterEach(() => {
    stepping = false
  })
  onScopeDispose(() => {
    stopListening()
    stopAfter()
  })
  return () => stepping
}
