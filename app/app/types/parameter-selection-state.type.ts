export interface ParameterSelection {
  provider: string | undefined
  network: string | undefined
  resolution: Resolution | undefined
  dataset: string | undefined
  parameters: string[]
  /** the parameters a link asked for while no dataset is chosen for them yet (GH-4875) */
  wanted?: string[]
  /** every selected parameter is carried by DWD DMO's long run alone */
  longRunOnly?: boolean
  dateRequired?: boolean
  /** what the network serves, from the coverage: a forecast's readings lie ahead of today */
  kind?: NetworkKind
}

export interface ParameterSelectionState {
  selection: ParameterSelection
}
