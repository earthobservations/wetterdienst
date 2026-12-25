// What the card of the previous or the next page says of it (GH-5123): the first sentence of the page's description, whole. The
// description is the first paragraph, cut after about 200 characters with `...` (`modules/docs/convert.ts`): a first sentence that the
// cut reaches ends at a word, with an ellipsis.

// the end of a sentence: its mark before a space or at the end of the text, whatever starts the next one (a sentence may start with
// `wetterdienst`), or before the three dots of a cut that fell right after it. Not the dot of an abbreviation, and not one of those three
const SENTENCE_END = /(?<!\b(?:e\.g|i\.e|etc|vs|cf)|\.\.)[.!?](?=\s|$|\.\.\.$)/

export function cardDescription(description: string): string {
  const end = SENTENCE_END.exec(description)
  if (end)
    return description.slice(0, end.index + 1)
  return description.replace(/[\s,;:.\-–]*\.\.\.$/, '…')
}
