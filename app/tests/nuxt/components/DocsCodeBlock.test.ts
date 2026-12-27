import { mountSuspended } from '@nuxt/test-utils/runtime'
import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { defineComponent, h } from 'vue'
import { UApp } from '#components'
import DocsCodeBlock from '~/components/DocsCodeBlock.vue'

// The copy button of a code block of the documentation says what it does in English, whatever the language of the page around it (GH-4709): the page of the
// documentation is `lang="en"`. Nuxt UI shares its locale between all components in the browser, so the block is mounted inside the app's `UApp`, in German.
afterEach(async () => {
  await useNuxtApp().$i18n.setLocale('en')
})

describe('the code block of the documentation', () => {
  it('names its copy button in English in a page of another language, also when it comes after the app', async () => {
    await useNuxtApp().$i18n.setLocale('de')
    const wrapper = await mountSuspended(defineComponent({
      setup: () => () => h(UApp, null, { default: () => h(DocsCodeBlock, null, { default: () => 'print(1)' }) }),
    }))
    await flushPromises()
    expect(wrapper.find('button[aria-label="Copy code to clipboard"]').exists()).toBe(true)
    expect(wrapper.find('pre').text()).toBe('print(1)')
    wrapper.unmount()
  })

  it('marks a recorded output, which the style sheet joins to the code above it', async () => {
    const wrapper = await mountSuspended(DocsCodeBlock, { attrs: { filename: 'Output' }, slots: { default: () => '1' } })
    expect(wrapper.classes()).toContain('docs-output')
    wrapper.unmount()
  })

  it('keeps the lines of an output of several whole and lets the keyboard scroll it, and wraps one line', async () => {
    const table = await mountSuspended(DocsCodeBlock, { attrs: { filename: 'Output', code: 'a\nb\n' }, slots: { default: () => 'a\nb' } })
    expect(table.classes()).toContain('docs-output-whole')
    expect(table.find('pre').attributes('tabindex')).toBe('0')
    table.unmount()

    for (const attrs of [{ filename: 'Output', code: 'one line\n' }, { filename: 'Output', code: 'one long line\n… (output cut)\n' }, { code: 'a\nb' }]) {
      const wraps = await mountSuspended(DocsCodeBlock, { attrs, slots: { default: () => 'x' } })
      expect(wraps.classes()).not.toContain('docs-output-whole')
      expect(wraps.find('pre').attributes('tabindex')).toBeUndefined()
      wraps.unmount()
    }
  })
})
