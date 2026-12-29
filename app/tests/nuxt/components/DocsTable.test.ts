import { mountSuspended } from '@nuxt/test-utils/runtime'
import { flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it } from 'vitest'
import { h } from 'vue'
import DocsTable from '~/components/DocsTable.vue'

// A table of the documentation that is wider than its box is a named stop of the keyboard, one that fits is none (GH-5037, GH-5058).
// happy-dom lays nothing out, so the widths are given; the scrolling itself is held by `tests/e2e/docs-tables.spec.ts`.

/** A page's text: a heading, a paragraph and the table in them */
async function mountTable({ scrollWidth, heading }: { scrollWidth: number, heading: boolean }) {
  Object.defineProperty(HTMLDivElement.prototype, 'scrollWidth', { configurable: true, get: () => scrollWidth })
  Object.defineProperty(HTMLDivElement.prototype, 'clientWidth', { configurable: true, get: () => 300 })
  const wrapper = await mountSuspended({
    render: () => h('div', { class: 'docs-prose' }, [
      ...(heading ? [h('h2', 'Errors'), h('p', 'What an answer says.')] : []),
      h(DocsTable, null, { default: () => h('thead', h('tr', [h('th', 'Status'), h('th', 'Meaning')])) }),
    ]),
  }, { attachTo: document.body })
  await flushPromises()
  return wrapper
}

describe('a table of the documentation', () => {
  afterEach(() => {
    delete (HTMLDivElement.prototype as { scrollWidth?: number }).scrollWidth
    delete (HTMLDivElement.prototype as { clientWidth?: number }).clientWidth
  })

  it('takes the focus where it scrolls, named by the heading before it', async () => {
    const wrapper = await mountTable({ scrollWidth: 500, heading: true })
    const box = wrapper.find('table').element.parentElement!
    expect(box.getAttribute('tabindex')).toBe('0')
    expect(box.getAttribute('role')).toBe('group')
    expect(box.getAttribute('aria-label')).toBe('Table: Errors')
    wrapper.unmount()
  })

  it('is told apart by the heading above where the same one stands over the tables of two datasets', async () => {
    Object.defineProperty(HTMLDivElement.prototype, 'scrollWidth', { configurable: true, get: () => 500 })
    Object.defineProperty(HTMLDivElement.prototype, 'clientWidth', { configurable: true, get: () => 300 })
    const table = () => h(DocsTable, null, { default: () => h('tbody', h('tr', [h('td', 'x')])) })
    const wrapper = await mountSuspended({
      render: () => h('div', { class: 'docs-prose' }, [
        h('h2', 'daily'),
        h('h3', 'kl'),
        // a heading beside the table's own, which is not one it is under
        h('h4', 'metadata'),
        h('h4', 'parameters'),
        table(),
        h('h3', 'solar'),
        h('h4', 'parameters'),
        table(),
      ]),
    }, { attachTo: document.body })
    await flushPromises()
    expect(wrapper.findAll('[role="group"]').map(box => box.attributes('aria-label'))).toEqual(['Table: kl, parameters', 'Table: solar, parameters'])
    wrapper.unmount()
  })

  it('is named by its column heads where no heading is before it', async () => {
    const wrapper = await mountTable({ scrollWidth: 500, heading: false })
    expect(wrapper.find('[role="group"]').attributes('aria-label')).toBe('Table: Status, Meaning')
    wrapper.unmount()
  })

  it('is no stop of the keyboard where it fits', async () => {
    const wrapper = await mountTable({ scrollWidth: 300, heading: true })
    const box = wrapper.find('table').element.parentElement!
    expect(['tabindex', 'role', 'aria-label'].map(name => box.getAttribute(name))).toEqual([null, null, null])
    wrapper.unmount()
  })
})
