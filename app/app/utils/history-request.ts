/**
 * The request the History page makes (`GET /api/history`), as one function of what the page holds (GH-4801): the page sends it, and "Get this data" writes its
 * snippets from it (`utils/data-request.ts`). Sections are sorted, so the order they were picked in does not make a request of its own.
 */
export function historyRequestQuery(input: { provider: string, network: string, parameters: string | undefined, stations: string, sections: readonly string[] }) {
  return {
    provider: input.provider,
    network: input.network,
    parameters: input.parameters,
    stations: input.stations || undefined,
    sections: input.sections.length ? [...input.sections].sort() : undefined,
  }
}
