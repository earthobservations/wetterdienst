// The two shapes of a line of Markdown that the conversion and the heading ids both look for: the opening or closing
// line of a fence, and an ATX heading. Read with string methods, not one regular expression each, so that no line of a
// page (214 KB for the REST API) can send the matcher into backtracking.

export interface Fence {
  /** the white space before the fence */
  indent: string
  /** the character the fence is made of: a backtick, a tilde or a colon */
  char: string
  /** how many of them */
  length: number
  /** what follows on the line, trimmed: the language, or `{name} argument` of a directive; empty for a closing fence */
  info: string
}

/** The fence a line opens or closes (three or more of one of the characters, which a line of text does not start with), or null */
export function fenceOf(line: string): Fence | null {
  const body = line.trimStart()
  const char = body[0]
  if (char !== '`' && char !== '~' && char !== ':')
    return null
  let length = 0
  while (body[length] === char)
    length++
  if (length < 3)
    return null
  return { indent: line.slice(0, line.length - body.length), char, length, info: body.slice(length).trim() }
}

/** Whether a line closes a fence that was opened by `open`: the same character, at least as many, and nothing after them */
export function closesFence(line: string, open: Fence): boolean {
  const fence = fenceOf(line)
  return fence !== null && fence.char === open.char && fence.length >= open.length && fence.info === ''
}

/** The level and the text of an ATX heading (`## Text`, closing `#`s dropped), or null for any other line */
export function headingOf(line: string): { level: number, text: string } | null {
  let level = 0
  while (line[level] === '#')
    level++
  if (level < 1 || level > 6 || (line[level] !== ' ' && line[level] !== '\t'))
    return null
  let text = line.slice(level + 1).trim()
  // a closing sequence of `#`, which a space or a tab separates from the text
  let end = text.length
  while (end > 0 && text[end - 1] === '#')
    end--
  if (end < text.length && (end === 0 || text[end - 1] === ' ' || text[end - 1] === '\t'))
    text = text.slice(0, end).trim()
  return text ? { level, text } : null
}
