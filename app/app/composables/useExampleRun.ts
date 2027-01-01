import type { ExampleTool } from '~/utils/examples'

/**
 * The tool whose example was pressed and that has a "Show" to press (GH-4789): the press on the example is that press too. A link opened any
 * other way (shared, in a new tab) fills the tool and leaves "Show" to the reader, as every link of those tools does.
 */
export function useExampleRun() {
  const pressed = useState<ExampleTool | null>('example-run', () => null)
  return {
    press: (tool: ExampleTool) => {
      pressed.value = tool
    },
    /** Whether the tool was made for a pressed example; asked once, at setup */
    take: (tool: ExampleTool) => {
      const mine = pressed.value === tool
      if (mine)
        pressed.value = null
      return mine
    },
  }
}
