/** One part of the method of the comparison: a heading and its paragraphs */
export interface CompareMethodSection {
  /** The heading's id within the page (`compare-years`): the anchor of the part */
  id: string
  title: string
  paragraphs: string[]
}

/**
 * The words of the method of the comparison of stations or places (GH-4826): the page of the methods has them as a section of its own and the comparison
 * itself as a disclosure. Long text, so it is written in German and English only, as the other long texts of the methods and the measurement are
 * (a reader of another language sees English with a note, a reader of Low German or Luxembourgish German). `{min}`, `{max}`, `{reach}`, `{radius}` and `{warn}` are the numbers of the
 * page's own rules (the fewest shared years, the longest period, the reach of a place in kilometres), which a test holds to the code.
 */
export interface CompareMethodTexts {
  title: string
  summary: string
  sections: CompareMethodSection[]
}
