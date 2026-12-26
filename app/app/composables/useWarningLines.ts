import type { ResponseWarning } from '#shared/types/api'
import type { ServerWarningWords, WarningLine } from '~/utils/response-warning'
import { warningLines } from '~/utils/response-warning'

/** The server's warnings in the words of the page and its language (`utils/response-warning.ts`) */
export function useWarningLines() {
  const { t } = useI18n()
  return (warnings: readonly ResponseWarning[], words: Omit<ServerWarningWords, 't'>): WarningLine[] =>
    warningLines(warnings, { t: (key, named) => named ? t(key, named) : t(key), ...words })
}

/** A station as a warning names it: by its name and id where the page knows the name, else by the id */
export function stationWords(names: ReadonlyMap<string, string | null | undefined>) {
  return (id: string) => {
    const name = names.get(id)
    return name ? `${name} (${id})` : id
  }
}
