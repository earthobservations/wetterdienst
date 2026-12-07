import { llmsText } from '../utils/docsLlms'

// The index of the documentation for tools that read it (GH-3419, llmstxt.org): a line for each page with the address of its Markdown. See `server/utils/docsLlms.ts`.
export default defineEventHandler(event => llmsText(event, 'llms.txt'))
