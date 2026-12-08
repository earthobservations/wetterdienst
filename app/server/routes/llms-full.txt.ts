import { llmsText } from '../utils/docsLlms'

// Every page of the documentation as Markdown in one file (GH-3419), for a tool that reads the whole of it. See `server/utils/docsLlms.ts`.
export default defineEventHandler(event => llmsText(event, 'llms-full.txt'))
