import { mount } from '@vue/test-utils'
import { nextTick, ref } from 'vue'
import { expect, it, vi } from 'vitest'
import ChatOverlays from '~/components/chat/ChatOverlays.vue'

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
