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

  it.each([
    ['an output wider than its box takes the focus, with a name', 'Output', 500, '0'],
    ['an output that fits its box does not', 'Output', 300, undefined],
    ['a wide block that is no output does not', undefined, 500, undefined],
  ])('%s', async (_, filename, width, tabindex) => {
    // happy-dom lays nothing out, so the widths are given
    Object.defineProperty(HTMLPreElement.prototype, 'scrollWidth', { configurable: true, get: () => width })
    Object.defineProperty(HTMLPreElement.prototype, 'clientWidth', { configurable: true, get: () => 300 })
    try {
      const wrapper = await mountSuspended(DocsCodeBlock, { attrs: { filename }, slots: { default: () => '1' } })
      await flushPromises()
      const pre = wrapper.find('pre')
      expect(pre.attributes('tabindex')).toBe(tabindex)
      expect(pre.attributes('aria-label')).toBe(tabindex ? 'Output' : undefined)
      // the box that scrolls is the only stop of the keyboard, and the only group of that name
      const stops = [wrapper.element, ...wrapper.element.querySelectorAll('[tabindex="0"]')].filter((element: Element) => element.getAttribute('tabindex') === '0')
      expect(stops).toHaveLength(tabindex ? 1 : 0)
      wrapper.unmount()
    }
    finally {
      delete (HTMLPreElement.prototype as { scrollWidth?: number }).scrollWidth
      delete (HTMLPreElement.prototype as { clientWidth?: number }).clientWidth
    }
  })
})
