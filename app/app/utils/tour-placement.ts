// Where a step of a guided tour (GH-5035) stands: the hole in the dimming around what it marks, and the hint beside
// it. The hint never covers the hole: where there is no room beside, above or below, it stands at the bottom and the
// hole ends above it. Pure, so that a unit test calls it with plain numbers.

export interface TourBox { left: number, top: number, width: number, height: number }
export interface Size { width: number, height: number }

export interface TourPlacement {
  /** The part of the window left undimmed, or null where there is nothing to mark (the whole window is dimmed) */
  hole: TourBox | null
  /** The hint's corner; null on a phone, where the hint is a sheet the style sheet puts at the bottom */
  hint: { left: number, top: number } | null
}

const PADDING = 6
const EDGE = 8
const GAP = 16

/** `value` held within `min` and `max`, `min` where the two cross */
const clamp = (value: number, min: number, max: number) => Math.max(min, Math.min(value, max))

/** The box around all of `boxes`, or null for none */
export function unionBox(boxes: readonly TourBox[]): TourBox | null {
  if (!boxes.length)
    return null
  const left = Math.min(...boxes.map(box => box.left))
  const top = Math.min(...boxes.map(box => box.top))
  return {
    left,
    top,
    width: Math.max(...boxes.map(box => box.left + box.width)) - left,
    height: Math.max(...boxes.map(box => box.top + box.height)) - top,
  }
}

/** The target with its margin, cut to the window and, at the bottom, to `floor` */
function holeAround(target: TourBox, view: Size, floor: number): TourBox | null {
  const left = Math.max(target.left - PADDING, 3)
  const right = Math.min(target.left + target.width + PADDING, view.width - 3)
  const top = Math.max(target.top - PADDING, 0)
  const bottom = Math.min(target.top + target.height + PADDING, floor)
  if (right <= left || bottom <= top)
    return null
  return { left, top, width: right - left, height: bottom - top }
}

/**
 * @param target what the step marks, in the window's coordinates, or null while it is not there
 * @param hint the hint's size
 * @param view the window's size
 * @param sheetTop on a phone, where the sheet at the bottom begins; null on anything wider
 */
export function placeTour(target: TourBox | null, hint: Size, view: Size, sheetTop: number | null): TourPlacement {
  if (sheetTop !== null)
    return { hole: target && holeAround(target, view, sheetTop - EDGE), hint: null }

  const corner = { left: Math.max(EDGE, (view.width - hint.width) / 2), top: Math.max(EDGE, view.height - hint.height - GAP) }
  if (!target)
    return { hole: null, hint: corner }
  const hole = holeAround(target, view, view.height)
  if (!hole)
    return { hole: null, hint: corner }

  const right = hole.left + hole.width
  const bottom = hole.top + hole.height
  const top = clamp(hole.top, EDGE, view.height - hint.height - EDGE)
  if (view.width - right >= hint.width + GAP + EDGE)
    return { hole, hint: { left: right + GAP, top } }
  if (hole.left >= hint.width + GAP + EDGE)
    return { hole, hint: { left: hole.left - GAP - hint.width, top } }
  const left = clamp(right - hint.width, EDGE, view.width - hint.width - EDGE)
  if (view.height - bottom >= hint.height + GAP + EDGE)
    return { hole, hint: { left, top: bottom + GAP } }
  if (hole.top >= hint.height + GAP + EDGE)
    return { hole, hint: { left, top: hole.top - GAP - hint.height } }
  // no room anywhere: the hint at the bottom, and the marked area ends above it
  const floor = view.height - hint.height - GAP
  return { hole: holeAround(target, view, floor - EDGE), hint: { left, top: floor } }
}

/**
 * Where the room a target is scrolled into ends, on anything wider than a phone: the window's end where the hint can
 * stand beside the target, else above the room the hint needs below it.
 */
export function roomBottom(target: TourBox, hint: Size, view: Size): number {
  const beside = Math.max(target.left, view.width - target.left - target.width) - PADDING >= hint.width + GAP + EDGE
  return beside ? view.height : view.height - hint.height - GAP - EDGE
}

/**
 * How far to scroll so that the target is in view: in the middle of the room left to it where it fits, else its top at
 * the top of that room.
 *
 * @param target in the window's coordinates
 * @param roomTop where the room begins (below the header)
 * @param roomBottom where it ends (the window's end, or the sheet)
 */
export function scrollDistance(target: TourBox, roomTop: number, roomBottom: number): number {
  const room = roomBottom - roomTop
  const at = target.height < room ? roomTop + (room - target.height) / 2 : roomTop
  return target.top - at
}
