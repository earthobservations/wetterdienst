// The pictures of the tools' About panels (GH-4673): files of Wikimedia Commons under a free licence (public domain, CC0, CC BY, CC BY-SA), downloaded
// once and served by the app itself from `public/about/`, so that no visitor's browser asks Wikimedia for anything and the privacy text and the
// Content-Security-Policy stay as they are. `scripts/about-images.json` records for each file where it is from, its licence, its author and how the files
// were made; `node scripts/about-images.mjs` checks it against the files and, with `--online`, against Commons. The alt text and the caption of each
// picture are in the catalogs (`toolAbout.images.<tool>`), in every language.

import type { IntroTool } from '~/utils/tool-intros'
import manifest from '../../scripts/about-images.json'

/** A file the app serves: one picture in one width */
export interface AboutImageFile {
  /** The path the app serves it at, `/about/<tool>-<width>.webp` */
  src: string
  width: number
  height: number
  bytes: number
  sha256: string
}

/** One picture, with what its licence asks to be shown with it */
export interface AboutImage {
  /** The page of the file on Wikimedia Commons, which the credit links to */
  commons: string
  /** Where the original was downloaded from (Wikimedia's file server) */
  original: string
  /** The licence as Commons names it (`CC BY-SA 4.0`, `Public domain`) */
  license: string
  /** The terms of the licence */
  licenseUrl: string
  /** The author, as Commons gives it */
  author: string
  /** Whether the files are changed copies of the original (resized, re-encoded), which a licence that asks for a note of changes needs said */
  modified: boolean
  /** The files, the smallest first */
  files: AboutImageFile[]
}

/** The licences the app takes a picture under: public domain, CC0, CC BY and CC BY-SA, any version */
export const FREE_LICENSES = /^(?:Public domain|CC0(?: 1\.0)?|CC BY(?:-SA)? \d\.\d)$/

const IMAGES = manifest.images as Partial<Record<IntroTool, AboutImage>>

/** The tools that have a picture, in the order of the app's tools */
export function toolsWithImage(tools: readonly IntroTool[]): IntroTool[] {
  return tools.filter(tool => IMAGES[tool])
}

/** The picture of a tool's About panel, or undefined where a picture would not explain anything */
export function aboutImageOf(tool: IntroTool): AboutImage | undefined {
  return IMAGES[tool]
}

/** The `srcset` of a picture: each file with its width */
export function srcsetOf(image: AboutImage): string {
  return image.files.map(file => `${file.src} ${file.width}w`).join(', ')
}

/** The largest file, which is what a browser without `srcset` takes and what the dimensions of the `<img>` are */
export function largestFile(image: AboutImage): AboutImageFile {
  return image.files.reduce((a, b) => (b.width > a.width ? b : a))
}
