import { mount } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import { ref } from 'vue'
import MessageContent from '~/components/chat/MessageContent.vue'
import ChatHistoryFloatingWindows from '~/components/chat/ChatHistoryFloatingWindows.vue'
import { useChatHistoryWindows } from '~/composables/chat/useChatHistoryWindows'

it('opens a group notice in order and preserves missing image positions', async () => {
  const original = process.client
  process.client = true
  try {
    const state = useChatHistoryWindows({ apiBase: '/api', selectedAccount: ref('test'), selectedContact: ref({ displayName: '排练群' }) })
    const message = {
      renderType: 'announcement', content: '通知\n[图片]\n结束', senderDisplayName: '老师',
      announcementItems: [{ content: '通知' }, { md5: 'a'.repeat(32), size: 123 }, { content: '结束' }]
    }
    const global = {
      stubs: { ErrorNotice: true },
      directives: { chatLazySrc: () => {}, chatMediaPerf: () => {} }
    }
    const card = mount(MessageContent, { global, props: { message, state } })
    expect(card.text()).toContain('了解更多')
    await card.get('button').trigger('click')
    const openImagePreview = vi.fn()
    const detail = mount(ChatHistoryFloatingWindows, { global, props: { state: { ...state, privacyMode: false, floatingWindows: state.floatingWindows.value, openImagePreview } } })
    expect(detail.text()).toContain('排练群')
    const img = detail.get('article img')
    await img.trigger('click')
    expect(openImagePreview).toHaveBeenCalledWith(expect.stringContaining('/announcement-image?account=test'))
    await img.trigger('error')
    expect(detail.get('article').text()).toContain('通知[图片未缓存]结束')
  } finally {
    process.client = original
  }
})
