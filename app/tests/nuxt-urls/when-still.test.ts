import { mountSuspended } from '@nuxt/test-utils/runtime'
import { afterEach, describe, expect, it, onTestFinished, vi } from 'vitest'
import { defineComponent, h } from 'vue'
import { useRouter } from '#app'

// What a component writes into its address when something arrives or a pause ends waits for a move of the reader's (GH-5147), with the app's own URLs.

async function harness(route: string) {
  let whenStill!: ReturnType<typeof useWhenStill>
  const wrapper = await mountSuspended(defineComponent({
    setup() {
      whenStill = useWhenStill()
      return () => h('div')
    },
  }), { route })
  onTestFinished(() => wrapper.unmount())
  return { whenStill, wrapper }
}

/** Holds back the messages of German until the returned function is called */
function holdGerman() {
  let release!: () => void
  const messages = new Promise<void>(resolve => (release = resolve))
  let loading = false
  onTestFinished(useNuxtApp().hook('i18n:beforeLocaleSwitch', async ({ newLocale }) => {
    if (newLocale === 'de') {
      loading = true
      await messages
    }
  }))
  return { release, started: () => vi.waitFor(() => expect(loading).toBe(true)) }
}

afterEach(async () => {
  await useRouter().replace('/')
  await vi.waitFor(() => expect(useNuxtApp().$i18n.locale.value).toBe('en'))
})

describe('a write that no click made (GH-5147)', () => {
  it('is made at once where the router is still, and while the page writes its own query', async () => {
    const { whenStill } = await harness('/map')
    const write = vi.fn()
    void whenStill(write)
    expect(write).toHaveBeenCalledOnce()
    const own = useRouter().replace('/map?q=a')
    void whenStill(write)
    expect(write).toHaveBeenCalledTimes(2)
    await own
  })

  it('waits for a change of language, and is made on the page in it', async () => {
    const { whenStill } = await harness('/map')
    const german = holdGerman()
    const move = navigateTo('/de/map', { replace: true })
    await german.started()
    const write = vi.fn(() => useRouter().currentRoute.value.path)
    const done = whenStill(write)
    expect(write).not.toHaveBeenCalled()
    german.release()
    await move
    await done
    expect(write).toHaveReturnedWith('/de/map')
  })

  it('is not made where the move leads to another page', async () => {
    const { whenStill } = await harness('/map')
    let arrive!: () => void
    const code = new Promise<void>(resolve => (arrive = resolve))
    let loading = false
    onTestFinished(useRouter().beforeResolve((to) => {
      if (to.path !== '/glossary')
        return
      loading = true
      return code
    }))
    const move = useRouter().push('/glossary')
    // the move is under way once its page's code is being waited for
    await vi.waitFor(() => expect(loading).toBe(true))
    const write = vi.fn()
    const done = whenStill(write)
    arrive()
    await move
    await done
    expect(write).not.toHaveBeenCalled()
  })

  it('is made after all where the move to another page is given up', async () => {
    const { whenStill } = await harness('/map')
    onTestFinished(useRouter().beforeResolve(to => to.path === '/glossary' ? false : undefined))
    const move = useRouter().push('/glossary')
    const write = vi.fn()
    await whenStill(write)
    await move
    expect(write).toHaveBeenCalledOnce()
  })

  it('is not made once the component is gone', async () => {
    const { whenStill, wrapper } = await harness('/map')
    const german = holdGerman()
    const move = navigateTo('/de/map', { replace: true })
    await german.started()
    const write = vi.fn()
    const done = whenStill(write)
    wrapper.unmount()
    german.release()
    await move
    await done
    expect(write).not.toHaveBeenCalled()
  })

  it.each([
    ['another language', '/fr/map'],
    ['another query of the page it is on', '/map?layer=ghcn'],
  ])('does not stay held where a change of language is overtaken by %s, and its messages come late', async (_, next) => {
    const { whenStill } = await harness('/map')
    const german = holdGerman()
    const overtaken = navigateTo('/de/map', { replace: true })
    await german.started()
    await navigateTo(next, { replace: true })
    german.release()
    await overtaken
    const write = vi.fn()
    await whenStill(write)
    expect(write).toHaveBeenCalledOnce()
  })
})
