<script setup lang="ts">
import { aboutImageOf } from '~/utils/about-images'
import { INTRO_TOOLS } from '~/utils/tool-intros'

const { t } = useI18n()
const localePath = useAppLocalePath()

// the title says which page this is: WCAG 2.4.2, and what a screen reader announces after a navigation
useHead({ title: () => t('about.title') })
// a card the search leads to (`/about#about-people`, GH-3790): scrolled to, and its heading has the focus
useRevealHash({ auto: true })

// Counted rather than written down: an age is wrong from the next birthday onwards, and nobody
// remembers to edit it. Kept as parts rather than a Date, so parsing never lands on the wrong side
// of a timezone boundary and turns the birthday into the day before.
const BIRTHDAY = { year: 1993, month: 11, day: 28 }

const age = computed(() => {
  const now = new Date()
  const years = now.getFullYear() - BIRTHDAY.year
  const hadBirthday = now.getMonth() + 1 > BIRTHDAY.month
    || (now.getMonth() + 1 === BIRTHDAY.month && now.getDate() >= BIRTHDAY.day)
  return hadBirthday ? years : years - 1
})

// The two people the project is credited to. Both cards render from the same shape, so the
// co-author is not a lesser layout than the maintainer -- only the facts differ, and the optional
// meta line is what carries the ones that exist for one and not the other.
const people = computed(() => [
  {
    key: 'maintainer',
    name: 'Benjamin Gutzmann',
    role: t('about.maintainerRole'),
    // one paragraph: the sentences read on from each other
    bio: `${t('about.maintainerBio')} ${t('about.maintainerText2')}`,
    githubAvatarId: '29654631',
    meta: [
      { icon: 'i-ph-map-pin', text: 'Hamburg' },
      { icon: 'i-ph-cake', text: t('about.maintainerAge', { age: age.value }) },
    ],
    links: [
      { icon: 'i-ph-github-logo', label: 'gutzbenj', to: 'https://github.com/gutzbenj' },
      { icon: 'i-ph-envelope-simple', label: 'benjamin@eobs.org', to: 'mailto:benjamin@eobs.org' },
      { icon: 'i-ph-linkedin-logo', label: 'LinkedIn', to: 'https://www.linkedin.com/in/benjamin-gutzmann-3792b1141/' },
      // rel="me" is what lets the Mastodon profile verify a link back to this site
      { icon: 'i-ph-mastodon-logo', label: '@gutzb3nj', to: 'https://mastodon.social/@gutzb3nj', rel: 'me noopener noreferrer' },
    ],
  },
  {
    key: 'coauthor',
    name: 'Andreas Motl',
    role: t('about.coAuthorRole'),
    bio: t('about.coAuthorBio'),
    githubAvatarId: '453543',
    // the city comes from the maintainer, who works with him; there is no age here because
    // Andreas has not published one, and his is not ours to go looking for
    meta: [
      { icon: 'i-ph-map-pin', text: 'Berlin' },
    ],
    links: [
      { icon: 'i-ph-github-logo', label: 'amotl', to: 'https://github.com/amotl' },
      { icon: 'i-ph-envelope-simple', label: 'andreas.motl@panodata.org', to: 'mailto:andreas.motl@panodata.org' },
    ],
  },
])

// The pictures of the tools' About panels and what their licences ask to be shown with them (GH-4673): each tool that has one, in the order of
// the app's tools; the same credit stands under the picture in the panel
const pictures = computed(() => INTRO_TOOLS.flatMap((tool) => {
  const image = aboutImageOf(tool)
  return image
    ? [{ tool, image, name: t(`nav.${tool === 'forecast' ? 'meteogram' : tool}`), caption: t(`toolAbout.images.${tool}.caption`), license: image.license === 'Public domain' ? t('toolAbout.publicDomain') : image.license, resized: image.modified && image.license !== 'Public domain' }]
    : []
}))
</script>

<template>
  <div class="frame">
    <PageHeader :title="t('about.title')" :lede="t('about.subtitle')" />
    <div class="page-body" data-width="read">
      <UCard>
        <template #header>
          <div class="flex items-center gap-2">
            <UIcon name="i-ph-info" class="text-primary-600 dark:text-primary-500 shrink-0" />
            <h2 id="about-project" tabindex="-1" class="text-lg font-bold focus-visible:outline-none">
              {{ t('about.projectTitle') }}
            </h2>
          </div>
        </template>
        <p class="text-gray-600 dark:text-gray-400 mb-4">
          {{ t('about.projectText1') }}
        </p>
        <p class="text-gray-600 dark:text-gray-400 mb-4">
          {{ t('about.projectText2') }}
        </p>
        <p class="text-gray-600 dark:text-gray-400">
          {{ t('about.projectText3') }}
        </p>
      </UCard>

      <!-- Both people in one section rather than a card each: a card header per person repeated the
         role line beneath it ("Maintainer" over "Creator and maintainer"), and a bare heading
         between two carded sections broke the rhythm of the page. One card, one heading, a rule
         between the two of them. -->
      <UCard>
        <template #header>
          <div class="flex items-center gap-2">
            <UIcon name="i-ph-users" class="text-primary-600 dark:text-primary-500 shrink-0" />
            <h2 id="about-people" tabindex="-1" class="text-lg font-bold focus-visible:outline-none">
              {{ t('about.peopleTitle') }}
            </h2>
          </div>
        </template>

        <div
          v-for="(person, index) in people"
          :key="person.key"
          :class="index > 0 ? 'mt-6 pt-6 border-t border-gray-200 dark:border-gray-800' : ''"
        >
          <div class="flex flex-col sm:flex-row gap-6">
            <div class="flex flex-col items-center gap-2 shrink-0">
              <a
                :href="person.links[0]?.to"
                target="_blank"
                class="group"
              >
                <img
                  :src="`https://avatars.githubusercontent.com/u/${person.githubAvatarId}`"
                  :alt="person.name"
                  class="w-24 h-24 rounded-full ring-2 ring-gray-200 dark:ring-gray-700 group-hover:ring-primary-500 transition-all"
                >
              </a>
              <span
                v-for="item in person.meta"
                :key="item.text"
                class="text-sm text-gray-500 dark:text-gray-400 flex items-center gap-1"
              >
                <UIcon :name="item.icon" class="shrink-0" />
                {{ item.text }}
              </span>
            </div>

            <div class="flex-1 space-y-3">
              <div>
                <h3 class="text-xl font-bold">
                  {{ person.name }}
                </h3>
                <p class="text-sm text-primary-700 dark:text-primary-400 font-medium">
                  {{ person.role }}
                </p>
              </div>

              <p class="text-gray-600 dark:text-gray-400">
                {{ person.bio }}
              </p>

              <div class="flex flex-wrap gap-2 pt-1">
                <UButton
                  v-for="link in person.links"
                  :key="link.to"
                  :to="link.to"
                  :target="link.to.startsWith('mailto:') ? undefined : '_blank'"
                  :rel="link.rel"
                  size="sm"
                  variant="outline"
                  :icon="link.icon"
                >
                  {{ link.label }}
                </UButton>
              </div>
            </div>
          </div>
        </div>

        <!-- about the project rather than about either person, so it sits under both of them -->
        <p class="mt-6 pt-6 border-t border-gray-200 dark:border-gray-800 text-sm text-gray-600 dark:text-gray-400">
          {{ t('about.contributorsText') }}
          <a
            href="https://github.com/earthobservations/wetterdienst/blob/main/CONTRIBUTORS.md"
            target="_blank"
            class="text-primary-700 dark:text-primary-500 underline hover:no-underline"
          >
            {{ t('about.contributorsLink') }}
          </a>
        </p>
      </UCard>

      <UCard>
        <template #header>
          <div class="flex items-center gap-2">
            <UIcon name="i-ph-image" class="text-primary-600 dark:text-primary-500 shrink-0" />
            <h2 id="about-pictures" tabindex="-1" class="text-lg font-bold focus-visible:outline-none">
              {{ t('toolAbout.creditsTitle') }}
            </h2>
          </div>
        </template>
        <p class="text-gray-600 dark:text-gray-400 mb-4">
          {{ t('toolAbout.creditsText') }}
        </p>
        <ul class="space-y-3 text-gray-600 dark:text-gray-400" data-testid="about-pictures">
          <li v-for="picture in pictures" :key="picture.tool" :data-tool="picture.tool">
            <span class="font-semibold text-highlighted">{{ picture.name }}</span>{{ t('common.colon') }}
            {{ picture.caption }}
            {{ picture.image.author }},
            <a :href="picture.image.licenseUrl" target="_blank" rel="noopener noreferrer" class="underline underline-offset-2">{{ picture.license }}</a>,
            <template v-if="picture.resized">
              {{ t('toolAbout.resized') }},
            </template>
            <a :href="picture.image.commons" target="_blank" rel="noopener noreferrer" class="underline underline-offset-2">{{ t('toolAbout.commons') }}</a>
          </li>
        </ul>
      </UCard>

      <UCard>
        <template #header>
          <div class="flex items-center gap-2">
            <UIcon name="i-ph-link" class="text-primary-600 dark:text-primary-500 shrink-0" />
            <h2 class="text-lg font-bold">
              {{ t('about.linksTitle') }}
            </h2>
          </div>
        </template>
        <div class="flex flex-wrap gap-2">
          <UButton
            to="https://github.com/earthobservations/wetterdienst"
            target="_blank"
            size="sm"
            variant="outline"
            icon="i-ph-github-logo"
          >
            {{ t('about.linkSource') }}
          </UButton>
          <UButton
            to="/docs"
            size="sm"
            variant="outline"
            icon="i-ph-book-open-text"
          >
            {{ t('about.linkDocs') }}
          </UButton>
          <UButton
            to="https://pypi.org/project/wetterdienst"
            target="_blank"
            size="sm"
            variant="outline"
            icon="i-ph-package"
          >
            {{ t('about.linkPypi') }}
          </UButton>
          <UButton
            :to="localePath('/support')"
            size="sm"
            variant="outline"
            icon="i-ph-heart"
          >
            {{ t('about.linkSupport') }}
          </UButton>
        </div>
      </UCard>
    </div>
  </div>
</template>
