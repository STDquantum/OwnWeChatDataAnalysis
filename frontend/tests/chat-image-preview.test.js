import { mount } from '@vue/test-utils'
import { defineComponent, h, nextTick, ref } from 'vue'
import { expect, it, vi } from 'vitest'
import ChatOverlays from '~/components/chat/ChatOverlays.vue'

import { useChatMessages } from '~/composables/chat/useChatMessages'
vi.mock('~/lib/server-error-logging', () => ({ reportServerError: vi.fn() }))
vi.mock('~/stores/chatAccounts', () => ({ useChatAccountsStore: () => ({ applySourceResponse: vi.fn() }) }))

it('keeps chat image dragging screen-relative after rotation and resets on navigation', async () => {
  const previewImageUrl = ref('/a.jpg')
  const state = {
    previewImageUrl,
    contextMenu: { visible: false },
    canSwitchPreviewImage: ref(true),
    showNextPreviewImage: () => { previewImageUrl.value = '/b.jpg' },
    showPrevPreviewImage: () => { previewImageUrl.value = '/a.jpg' },
    closeImagePreview: () => { previewImageUrl.value = null },
  }
  const page = mount(ChatOverlays, {
    props: { state },
    global: { stubs: { ChatHistoryFloatingWindows: true }, config: { warnHandler: () => {} } },
  })
  try {
    const img = page.get('img[alt="预览"]')
    img.element.setPointerCapture = vi.fn()
    img.element.getBoundingClientRect = () => ({ width: 600, height: 800 })
    const point = (type, x, y) => img.trigger(type, { pointerId: 1, button: 0, clientX: x, clientY: y })
    await point('pointerdown', 0, 0)
    expect(img.element.setPointerCapture).not.toHaveBeenCalled()
    await img.trigger('wheel', { deltaY: -120 })
    await page.get('[title="顺时针旋转"]').trigger('click')
    await point('pointerdown', 0, 0)
    await point('pointermove', 900, 200)
    expect(img.element.style.transform).toBe('rotate(90deg) scale(1.12) translate(25%, -50%)')
    await point('pointermove', -900, -900)
    expect(img.element.style.transform).toContain('translate(-50%, 50%)')
    await point('pointerup', -900, -900)
    await img.trigger('dblclick')
    expect(img.element.style.transform).toContain('scale(1.12)')
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight' }))
    await nextTick()
    expect(img.attributes('src')).toBe('/b.jpg')
    expect(img.element.style.transform).toBe('scale(1) translate(0%, 0%)')
    await page.get('[aria-label="关闭预览"]').trigger('click')
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft' }))
    expect(previewImageUrl.value).toBeNull()
  } finally {
    page.unmount()
  }
})

it('browses mixed media without wrapping and seeks within video', async () => {
  const listChatMessages = vi.fn()
    .mockResolvedValueOnce({ messages: [{ id: 'text', renderType: 'text' }], hasMore: true })
    .mockResolvedValueOnce({ messages: [{ id: 'older', renderType: 'image', imageUrl: 'https://example.org/older.jpg' }], hasMore: false })
  let state
  const host = mount(defineComponent({
    setup() {
      state = useChatMessages({
        api: { listChatMessages }, apiBase: '/api', selectedAccount: ref('account'),
        selectedContact: ref({ username: 'friend' }), realtimeEnabled: ref(false),
        privacyMode: ref(false), searchContext: ref({ active: false })
      })
      return () => h('div')
    }
  }))
  state.allMessages.value.friend = [
    { id: '1', renderType: 'image', imageUrl: '/a.jpg' },
    { id: '2', renderType: 'video', videoUrl: '/b.mp4', videoThumbUrl: '/b.jpg' },
    { id: '3', renderType: 'image', imageUrl: '/c.jpg' }
  ]
  state.contextMenu = { visible: false }
  state.openImagePreview('/c.jpg')
  const page = mount(ChatOverlays, {
    props: { state },
    global: { stubs: { ChatHistoryFloatingWindows: true }, config: { warnHandler: () => {} } },
  })
  try {
    state.showNextPreviewImage()
    expect(state.previewImageIndex.value).toBe(2)
    await page.get('[title="上一个"]').trigger('click')
    const video = page.get('video')
    Object.defineProperty(video.element, 'duration', { value: 12 })
    video.element.currentTime = 8
    const press = key => document.dispatchEvent(new KeyboardEvent('keydown', { key }))
    press('ArrowLeft')
    expect(video.element.currentTime).toBe(3)
    press('ArrowRight')
    press('ArrowRight')
    expect(video.element.currentTime).toBe(12)
    await video.trigger('wheel', { deltaY: -120 })
    expect(video.element.style.transform).toContain('scale(1.12)')
    await page.get('[title="上一个"]').trigger('click')
    press('ArrowLeft')
    expect(page.get('img[alt="预览"]').attributes('src')).toBe('/a.jpg')
    expect(page.find('[title="上一个"]').exists()).toBe(false)
    state.messagesMeta.value.friend = { hasMore: true }
    await state.showPrevPreviewImage()
    expect(listChatMessages).toHaveBeenCalledTimes(2)
    expect(state.previewImageItems.value[0].id).toBe('older')
    expect(state.previewImageIndex.value).toBe(0)
    expect(state.canPrevMedia.value).toBe(false)
    state.openVideoPreview('/b.mp4', '/b.jpg')
    state.showNextPreviewImage()
    expect(state.previewImageUrl.value).toBe('/c.jpg')
  } finally {
    page.unmount()
    host.unmount()
  }
})
