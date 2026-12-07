// The recorded outputs of the `{code-cell}` blocks (GH-3419). The pages do not run their cells (the app has no Python and no
// network to the providers): `tests/test_docs_samples.py` records what each cell prints, on the release and every week, into one
// JSON document (`WD_DOCS_RECORD`, by default `.docs-generated/outputs.json`), and the conversion puts the text after the code of
// the cell where the cell's code is still the code that printed it. A cell that was edited since shows its code alone until the next
// recording; a cell that failed when it was recorded shows no output (the recording job has failed for it).

import { existsSync, readFileSync } from 'node:fs'

export interface RecordedCell {
  /** The place of the cell on its page: the number of the `{code-cell}` block, counted from 0 */
  index: number
  line: number
  /** `cell_hash` of the code that was run */
  hash: string
  output: string
  error: string | null
}

export interface OutputsDocument {
  version: 1
  pages: Record<string, RecordedCell[]>
}

/** The document at a path, or undefined where there is none or it is not one this build reads (said in `problem`) */
export function readOutputs(path: string): { document?: OutputsDocument, problem?: string } {
  if (!existsSync(path))
    return {}
  try {
    const document = JSON.parse(readFileSync(path, 'utf8')) as Partial<OutputsDocument>
    if (document.version !== 1 || typeof document.pages !== 'object' || document.pages === null)
      return { problem: `${path} is no document of version 1 of the outputs` }
    return { document: document as OutputsDocument }
  }
  catch (error) {
    return { problem: `${path} cannot be read: ${(error as Error).message}` }
  }
}

export interface OutputLookup {
  /** The output to put after the cell, or undefined: none recorded, recorded for other code, or recorded as failed */
  (file: string, index: number, hash: string): string | undefined
  /** What the lookups found, for the report of the build */
  stats: { shown: number, stale: number, failed: number }
}

export function outputLookup(document: OutputsDocument | undefined): OutputLookup {
  const stats = { shown: 0, stale: 0, failed: 0 }
  const lookup = ((file: string, index: number, hash: string) => {
    const cell = document?.pages[file]?.find(recorded => recorded.index === index)
    if (!cell)
      return undefined
    if (cell.hash !== hash) {
      stats.stale++
      return undefined
    }
    if (cell.error) {
      stats.failed++
      return undefined
    }
    if (!cell.output.trim())
      return undefined
    stats.shown++
    return cell.output
  }) as OutputLookup
  lookup.stats = stats
  return lookup
}
