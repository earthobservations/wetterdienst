/**
 * Text that goes into an SVG document the app's server answers (the climate stripes of `/stripes.svg`, GH-4581, the warnings badge of
 * `/warnings.svg`, GH-4582, and the forecast of `/meteogram.svg`, GH-4583): what XML allows in a document, how a line of text is cut, and sizes kept in bounds. Text from outside (a station's
 * name, a credit line, a place the caller wrote) comes through here, so that a document is always well-formed and nothing in it opens a tag.
 */

/** Whether a code point is one XML 1.0 allows in a document (`Char`), the C1 controls (U+007F to U+009F) left out as well, which it allows but discourages */
function isXmlChar(code: number): boolean {
  return code === 0x9 || code === 0xA || code === 0xD
    || (code >= 0x20 && code < 0x7F)
    || (code >= 0xA0 && code <= 0xD7FF)
    || (code >= 0xE000 && code <= 0xFFFD)
    || (code >= 0x10000 && code <= 0x10FFFF)
}

/**
 * Text as it may stand in XML: the characters XML does not allow at all (the C0 and C1 controls but tab, line feed and carriage
 * return, a lone surrogate, U+FFFE and U+FFFF) are left out, which would make the document not well-formed (an image that does not
 * show), and the five characters it reserves are written as entities. Backend text (a station's name, a credit line) comes through here.
 */
export function escapeSvgText(text: string): string {
  return Array.from(text).filter(character => isXmlChar(character.codePointAt(0)!)).join('').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;').replaceAll('\'', '&apos;')
}

/** The number of px of `value` kept inside `[min, max]`, whole */
export function clampSize(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, Math.round(value)))
}

/** Text with no control character, cut to `max` characters with an ellipsis where it is longer */
export function tidyText(text: string, max: number): string {
  // a line: no newline, tab or other control character, however it came
  const plain = Array.from(text, (character) => {
    const code = character.codePointAt(0)!
    return code < 32 || (code >= 127 && code <= 159) ? ' ' : character
  }).join('').replace(/ {2,}/g, ' ').trim()
  const characters = [...plain]
  return characters.length > max ? `${characters.slice(0, max - 1).join('').trimEnd()}…` : plain
}

/** Text that fits `width` px at `size` px type (Arial's average character is about half an em), cut with an ellipsis where it would not */
export function fitSvgText(text: string, width: number, size: number): string {
  return tidyText(text, Math.max(4, Math.floor(width / (size * 0.55))))
}

/** A whole document with the characters XML does not allow left out (`escapeSvgText` does it for a text; this is for a document that others' drawings have been put into) */
export function stripNonXmlChars(document: string): string {
  return Array.from(document).filter(character => isXmlChar(character.codePointAt(0)!)).join('')
}
