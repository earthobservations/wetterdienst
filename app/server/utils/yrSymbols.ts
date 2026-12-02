import type { YrSymbol } from '../../app/utils/weather-symbols'
import { Buffer } from 'node:buffer'
import { YR_SYMBOLS, YR_SYMBOLS_ASSET } from '../../app/utils/weather-symbols'

// The files of Yr's weather symbols (`public/yr-symbols/<mode>/<id>.svg`) as the app's server reads them, to draw them inline in the forecast image
// (`/meteogram.svg`, GH-4583). `nuxt.config.ts` declares the folder a server asset (`nitro.serverAssets`, base name `yr-symbols`), which the build
// puts into the server's bundle: the server has no `public/` folder of its own to read at run time, and fetches nothing.

/** The text of a symbol's file in a mode, or undefined where there is none */
export type SymbolFiles = (symbol: YrSymbol, dark: boolean) => Promise<string | undefined>

/** The files from the server's assets */
export const assetSymbolFiles: SymbolFiles = async (symbol, dark) => {
  const item = await useStorage(`assets:${YR_SYMBOLS_ASSET}`).getItem<unknown>(`${dark ? 'darkmode' : 'lightmode'}:${symbol}.svg`)
  if (typeof item === 'string')
    return item
  return item instanceof Uint8Array ? Buffer.from(item).toString('utf8') : undefined
}

/**
 * The symbols of a mode, each file read once: the sources by the symbol's id, for the symbols there is a file of. Kept for the life of the process
 * (15 files of 0.5 to 4 kB for each mode).
 */
export function symbolSources(files: SymbolFiles = assetSymbolFiles): (dark: boolean) => Promise<Map<string, string>> {
  const modes = new Map<boolean, Promise<Map<string, string>>>()
  return (dark) => {
    let held = modes.get(dark)
    if (!held) {
      held = Promise.all(YR_SYMBOLS.map(async symbol => [symbol, await files(symbol, dark)] as const))
        .then((read) => {
          const found = new Map(read.filter((entry): entry is readonly [YrSymbol, string] => entry[1] !== undefined))
          // none found is a server whose assets are not there: the image is drawn without symbols, and the next one looks again
          if (found.size === 0) {
            console.error(`The weather symbols of Yr (${dark ? 'darkmode' : 'lightmode'}) are not in the server's assets.`)
            modes.delete(dark)
          }
          return found
        })
      modes.set(dark, held)
      // a read that failed is read again by the next image, never kept
      held.catch(() => {
        if (modes.get(dark) === held)
          modes.delete(dark)
      })
    }
    return held
  }
}
