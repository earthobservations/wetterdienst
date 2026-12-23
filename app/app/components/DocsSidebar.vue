<script setup lang="ts">
import type { DocsMenuGroup } from '~/utils/docs-navigation'

// The side menu of the documentation (GH-3419, GH-5029): the part of the documentation the page is in (`docsMenu`), as plain links under
// headings, at most two levels deep, so it is all there without a script. The documentation is English (it has no catalogue of its own),
// and the menu says so (`lang="en"`, GH-4709, WCAG 3.1.2): the page around it may be in another language.
const props = defineProps<{ menu: DocsMenuGroup[], path: string }>()
const id = useId()

// the landmark is named after the part of the documentation it lists, or "Sections" on the home, which lists the four
const { data: groups } = useDocsNavigationFile()
const label = computed(() => {
  const section = sectionOfPath(groups.value, props.path)
  return section ? `${section.label} pages` : 'Sections'
})
</script>

<template>
  <nav class="docs-sidebar grid gap-5 text-sm" lang="en" :aria-label="label" data-testid="docs-sidebar">
    <div v-for="(group, index) in menu" :key="group.heading ?? `links-${index}`">
      <h2 v-if="group.heading" :id="`${id}-${index}`" class="px-2.5 pb-1.5 font-medium text-muted">
        {{ group.heading }}
      </h2>
      <ul :aria-labelledby="group.heading ? `${id}-${index}` : undefined">
        <li v-for="item in group.items" :key="item.path">
          <!-- `exact`: only the page at this very address is the current one, not the pages below it -->
          <NuxtLink :to="item.path" class="docs-menu-link" :aria-current="item.path === path ? 'page' : undefined" :aria-label="item.name">
            {{ item.title }}
          </NuxtLink>
          <ul v-if="item.children" class="docs-menu-below">
            <li v-for="child in item.children" :key="child.path">
              <NuxtLink :to="child.path" class="docs-menu-link" :aria-current="child.path === path ? 'page' : undefined">
                {{ child.title }}
              </NuxtLink>
            </li>
          </ul>
        </li>
      </ul>
    </div>
  </nav>
</template>
