import { COMPARE, TOOLS } from '~/utils/sections'

/** The paths of the tools, whose address holds the view that is on the screen */
const TOOL_PATHS = new Set([...TOOLS, COMPARE].map(tool => tool.to))

/** A path as the router matches it: with a slash at its end or without */
const withoutSlash = (path: string) => path.replace(/\/+$/, '') || '/'

/**
 * Where a link of the navigation to a page goes (GH-4853): to the page's address in the page's language (`useAppLocalePath`), except to the tool that is open,
 * where it is the address the tool has now. The tools write what they show into the address, and a click on the tab of the tool one is in is no wish to start
 * over: a bare address would be left beside the view, which a reload would not bring back and a shared link would not hold. The router does nothing for the
 * address it is at; a middle or Ctrl click opens the same view in a new tab.
 *
 * Only once the app has mounted: the server's HTML carries the bare links, the same for every address of a page.
 *
 * @returns A function that takes a path without a language prefix (`/stripes`)
 */
export function useNavTarget() {
  const localePath = useAppLocalePath()
  const router = useRouter()
  const mounted = useMounted()
  return (to: string): string => {
    const target = localePath(to)
    const current = router.currentRoute.value
    if (!mounted.value || !TOOL_PATHS.has(to) || withoutSlash(current.path) !== withoutSlash(target))
      return target
    // without the anchor, which is no part of the view
    return current.fullPath.split('#')[0]!
  }
}
