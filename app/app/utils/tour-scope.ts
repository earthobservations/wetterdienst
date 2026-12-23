import type { InjectionKey } from 'vue'

/** What a copy of a tool that a tour shows (GH-5035) asks for its lists under, so that it shares none with the reader's */
export const TOUR_FETCH_SCOPE: InjectionKey<string | undefined> = Symbol('tour-fetch-scope')
