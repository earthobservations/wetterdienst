// The text of a Commons metadata field, which is HTML (`<a href=...>Zonk43</a>`): the tags removed and the white space made one space. The removal is
// repeated until the string stops changing (`<scr<script>ipt>` becomes `<script>` after one pass), and what is left of `<` and `>` is dropped, so the result
// holds no markup at all. It is only compared with the manifest, never put in a page.

/**
 * @param {unknown} html
 * @returns {string} the text, with no `<` or `>` in it
 */
export function strip(html) {
  let text = String(html ?? '')
  for (let previous = ''; previous !== text;) {
    previous = text
    text = text.replace(/<[^<>]*>/g, '')
  }
  return text.replace(/[<>]/g, '').replace(/\s+/g, ' ').trim()
}
