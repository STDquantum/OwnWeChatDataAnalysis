import { mount } from '@vue/test-utils'
import * as vue from 'vue'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import SnsNoteCard from '~/components/SnsNoteCard.vue'
import Sns from '~/pages/sns.vue'

vi.mock('~/stores/chatAccounts', () => ({
  useChatAccountsStore: () => vue.reactive({ selectedAccount: vue.ref(''), ensureLoaded: vi.fn() }),
}))
vi.mock('~/stores/privacy', () => ({
  usePrivacyStore: () => vue.reactive({ privacyMode: vue.ref(false), init: vi.fn() }),
}))

let page
beforeEach(() => {
  for (const name of ['ref', 'reactive', 'computed', 'watch', 'nextTick', 'onMounted', 'onUnmounted']) {
    vi.stubGlobal(name, vue[name])
  }
  vi.stubGlobal('useApiBase', () => '/api')
  vi.stubGlobal('useHead', vi.fn())
  vi.stubGlobal('useApi', () => ({}))
  vi.stubGlobal('process', { ...process, client: true })
  page = mount(Sns, { global: { config: { warnHandler: () => {} } } })
})

afterEach(() => {
  page?.unmount()
  vi.unstubAllGlobals()
})

async function press(key) {
  document.dispatchEvent(new KeyboardEvent('keydown', { key }))
  await vue.nextTick()
}

it('opens a single cover without gallery navigation', async () => {
  const selector = 'button[aria-label="放大查看朋友圈封面"]'
  expect(page.find(selector).exists()).toBe(false)
  page.vm.activeCover = { id: 'b', type: 7, media: [{ type: 2, url: '/api/b.jpg' }] }
  await vue.nextTick()
  expect(page.find('[title="下一张封面"]').exists()).toBe(false)
  await page.get(selector).trigger('click')
  const full = 'img[alt="朋友圈封面大图"]'
  expect(page.get(full).attributes('src')).toBe('/api/b.jpg')
  await page.get(full).trigger('wheel', { deltaY: -120 })
  expect(page.get(full).element.style.transform).toContain('scale(1.12)')
  await press('ArrowLeft')
  expect(page.get(full).attributes('src')).toBe('/api/b.jpg')
  expect(page.find('[aria-label="下一项"]').exists()).toBe(false)
  await press('Escape')
  expect(page.find(full).exists()).toBe(false)
  expect(page.get('img[alt="朋友圈封面"]').attributes('src')).toBe('/api/b.jpg')
})

it('matches initials and syllable prefixes in both contact lists', async () => {
  page.vm.snsUsers = [
    { username: 'wxid_test', displayName: '张静妍', postCount: 2,
      pinyinForms: [['zjy', 'zhangjingyan', [0, 5, 9]]] },
    { username: 'other', displayName: 'Other', postCount: 1 },
  ]
  for (const query of ['zjy', ' ZJY ', 'zhangjingyan', 'jingy', '静妍', 'wxid_test', 'ang']) {
    page.vm.snsUserQuery = query
    page.vm.exportSearchQuery = query
    const expected = query === 'ang' ? [] : ['张静妍']
    for (const list of [page.vm.filteredSnsUsers, page.vm.exportFilteredSnsUsers]) {
      expect(list.map(user => user.displayName)).toEqual(expected)
    }
  }
})

it.each([
  [800, 600, 8],
  [51, 560, 1200 / 51 * 8],
  [560, 51, 800 / 51 * 8],
])('scales a %i × %i fitted image to its detail limit', async (width, height, limit) => {
  const media = [{ type: 2, url: '/api/photo.jpg' }]
  page.vm.onMediaClick({ media }, media[0])
  await vue.nextTick()
  const img = page.get('img[alt="预览"]')
  Object.defineProperties(img.element, {
    offsetWidth: { value: width }, offsetHeight: { value: height },
  })
  Object.defineProperties(img.element.parentElement.parentElement, {
    clientWidth: { value: 1200 }, clientHeight: { value: 800 },
  })
  for (let i = 0; i < 55; i++) await img.trigger('wheel', { deltaY: -120 })
  expect(img.element.style.transform).toContain(`scale(${limit})`)
  for (let i = 0; i < 55; i++) await img.trigger('wheel', { deltaY: 120 })
  expect(img.element.style.transform).toContain('scale(1)')
  await press('Escape')
})

it('only pans zoomed images and stops each edge at the preview centre', async () => {
  const media = [{ type: 2, url: '/api/a.jpg' }, { type: 2, url: '/api/b.jpg' }]
  page.vm.onMediaClick({ media }, media[0], 0)
  await vue.nextTick()
  const img = page.get('img[alt="预览"]')
  img.element.getBoundingClientRect = () => ({ width: 800, height: 600 })
  img.element.setPointerCapture = vi.fn()
  const point = (type, x, y) => img.trigger(type, { pointerId: 1, button: 0, clientX: x, clientY: y })
  await point('pointerdown', 0, 0)
  expect(img.element.setPointerCapture).not.toHaveBeenCalled()
  await img.trigger('wheel', { deltaY: -120 })
  await point('pointerdown', 0, 0)
  await point('pointermove', 900, -900)
  expect(img.element.style.transform).toContain('translate(50%, -50%)')
  await point('pointermove', -900, 900)
  expect(img.element.style.transform).toContain('translate(-50%, 50%)')
  await point('pointerup', -900, 900)
  await img.trigger('dblclick')
  expect(img.element.style.transform).toContain('scale(1.12)')
  await img.trigger('wheel', { deltaY: 120 })
  expect(img.element.style.transform).toBe('scale(1) translate(0%, 0%)')
  await img.trigger('wheel', { deltaY: -120 })
  await press('ArrowRight')
  expect(page.get('img[alt="预览"]').element.style.transform).toBe('scale(1) translate(0%, 0%)')
  await page.get('[aria-label="关闭预览"]').trigger('click')
  expect(page.find('img[alt="预览"]').exists()).toBe(false)
})

it('switches between ordinary photos and respects both ends', async () => {
  const media = [{ type: 2, url: '/api/a.jpg' }, { type: 2, url: '/api/b.jpg' }]
  page.vm.onMediaClick({ media }, media[0], 0)
  await vue.nextTick()
  expect(page.get('[aria-label="上一项"]').element.disabled).toBe(true)
  await page.get('[aria-label="下一项"]').trigger('click')
  expect(page.get('img[alt="预览"]').attributes('src')).toBe('/api/b.jpg')
  await press('ArrowRight')
  expect(page.text()).toContain('2 / 2')
  await press('ArrowLeft')
  expect(page.get('img[alt="预览"]').attributes('src')).toBe('/api/a.jpg')
  await press('Escape')
  expect(page.find('img[alt="预览"]').exists()).toBe(false)
})

it('opens note images, videos and posters in order, ignoring text and missing media', async () => {
  const items = ['text', 'image', 'video', 'text', 'video', 'image'].map((kind, i) => ({ kind, label: String(i), text: 'abc' }))
  const post = { id: '123', note: { items } }
  const card = mount(SnsNoteCard, { props: { post, useCache: true, account: 'me',
    onPreview: (media, idx) => page.vm.onMediaClick(post, media[idx], idx, media),
  } })
  card.element.open = true
  await card.trigger('toggle')
  await card.findAll('video')[1].trigger('error')
  await card.get('img[alt="5"]').trigger('error')
  await card.get('button[aria-label="预览 1"]').trigger('click')
  expect(page.get('img[alt="1"]').attributes('src')).toContain('index=1&thumbnail=0')
  await press('ArrowRight')
  expect(page.get('video').attributes('src')).toContain('index=2&thumbnail=0')
  await press('ArrowRight')
  expect(page.get('img[alt="4"]').attributes('src')).toContain('index=4&thumbnail=1')
  expect(page.text()).toContain('3 / 3')
  await press('Escape')
  card.unmount()
})
