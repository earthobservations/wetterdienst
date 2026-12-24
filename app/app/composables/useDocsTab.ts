// The variant of the examples a reader has chosen in the documentation (GH-5029): Python, the command line, REST or MCP. It is one
// for all blocks of all pages, and kept in the browser (localStorage `wd-docs-tab`, named on the privacy page), written only when a
// tab is chosen. What is shown follows the attribute `data-docs-tab` of <html> (`main.css`), which a script at the top of the page's
// head sets before the page is drawn (`layouts/docs.vue`), so the choice does not move the text when the app takes over.

export const DOCS_TAB_STORAGE_KEY = 'wd-docs-tab'

const NAMES = /^(?:python|cli|rest|mcp)$/

/** The script of the head: the stored choice as `data-docs-tab`. A browser that refuses its storage keeps the first tabs */
export const DOCS_TAB_SCRIPT = `try{var t=localStorage.getItem('${DOCS_TAB_STORAGE_KEY}');if(${NAMES}.test(t))document.documentElement.dataset.docsTab=t}catch(e){}`

function stored(): string | null {
  try {
    const value = localStorage.getItem(DOCS_TAB_STORAGE_KEY)
    return value && NAMES.test(value) ? value : null
  }
  catch {
    return null
  }
}

export function useDocsTab() {
  // null until the app has read it: the server does not know it, and the first render of the browser is the server's
  const choice = useState<string | null>('docs:tab', () => null)
  onMounted(() => {
    choice.value ??= stored()
    // the script of the head has not run where the reader came to the documentation from another page of the app
    if (choice.value)
      document.documentElement.dataset.docsTab = choice.value
  })
  function choose(name: string) {
    choice.value = name
    document.documentElement.dataset.docsTab = name
    try {
      localStorage.setItem(DOCS_TAB_STORAGE_KEY, name)
    }
    catch {
      // the choice is the visit's
    }
  }
  return { choice, choose }
}
