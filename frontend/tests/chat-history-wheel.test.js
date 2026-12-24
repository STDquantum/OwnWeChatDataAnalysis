import { mount } from '@vue/test-utils'
import { defineComponent, h, ref } from 'vue'
import { afterEach, expect, it, vi } from 'vitest'
import MessageList from '../components/chat/MessageList.vue'
import { createEmptySearchContext, useChatSearch } from '../composables/chat/useChatSearch'

let wrapper
afterEach(() => {
  wrapper?.unmount()
  vi.unstubAllGlobals()
})

function setup() {
  vi.stubGlobal('useSettingsDialog', () => ({ openDialog: vi.fn() }))
  const state = {
    api: {}, contacts: ref([]), selectedAccount: ref('account'),
    selectedContact: ref({ username: 'chat' }), privacyMode: ref(false), allMessages: ref({}),
    messagesMeta: ref({}), messages: ref([]), renderMessages: ref([]), messageContainerRef: ref(null),
    messagePageSize: 50, hasMoreMessages: ref(true), isLoadingMessages: ref(false),
    messagesError: ref(''), normalizeMessage: msg => msg, updateJumpToBottomState: vi.fn(),
    scrollToMessageId: vi.fn(), flashMessage: vi.fn(), highlightMessageId: ref(''),
    searchContext: ref(createEmptySearchContext()), selectContact: vi.fn(),
    loadMoreMessages: vi.fn(() => { state.isLoadingMessages.value = true })
  }
  wrapper = mount(defineComponent({
    setup() {
      Object.assign(state, useChatSearch(state))
      return () => h(MessageList, { state })
    }
  }), { global: { stubs: { ErrorNotice: true, MessageItem: true } } })
  return state
}

it('loads on an upward wheel without a scroll event, reports progress and permits another scan', async () => {
  const state = setup()
  const list = wrapper.get('.message-list')
  await list.trigger('wheel', { deltaY: -100 })
  expect(state.loadMoreMessages).toHaveBeenCalledTimes(1)
  expect(wrapper.text()).toContain('正在加载')
  await list.trigger('wheel', { deltaY: -50 })
  await list.trigger('scroll')
  expect(state.loadMoreMessages).toHaveBeenCalledTimes(1)
  state.messagesMeta.value = { chat: { emptyFilterPage: true } }
  state.isLoadingMessages.value = false
  await wrapper.vm.$nextTick()
  expect(wrapper.text()).toContain('本次未找到')
  await list.trigger('wheel', { deltaY: -30 })
  expect(state.loadMoreMessages).toHaveBeenCalledTimes(2)
  state.isLoadingMessages.value = false
  await wrapper.vm.$nextTick()
  await wrapper.get('button').trigger('click')
  expect(state.loadMoreMessages).toHaveBeenCalledTimes(3)
})

it('ignores zoom, horizontal and downward gestures, and stops at the oldest page', async () => {
  const state = setup()
  await wrapper.trigger('wheel', { deltaY: 10 })
  await wrapper.trigger('wheel', { deltaY: -10, ctrlKey: true })
  await wrapper.trigger('wheel', { deltaY: -10, deltaX: 100 })
  wrapper.element.scrollTop = 500
  await wrapper.trigger('wheel', { deltaY: -10 })
  wrapper.element.scrollTop = 0
  state.hasMoreMessages.value = false
  await wrapper.trigger('wheel', { deltaY: -10 })
  expect(state.loadMoreMessages).not.toHaveBeenCalled()
  expect(wrapper.find('button').exists()).toBe(false)
})

it('supports a second wheel at the top after normal scroll prefetch without leaving the top zone', async () => {
  const state = setup()
  wrapper.element.scrollTop = 120
  await wrapper.trigger('scroll')
  expect(state.loadMoreMessages).toHaveBeenCalledTimes(1)
  state.isLoadingMessages.value = false
  wrapper.element.scrollTop = 0
  await wrapper.trigger('scroll')
  expect(state.loadMoreMessages).toHaveBeenCalledTimes(1)
  await wrapper.trigger('wheel', { deltaY: -10 })
  expect(state.loadMoreMessages).toHaveBeenCalledTimes(2)
})

it('opens the exact packet and restores the receipt list, filter and scroll position', async () => {
  const state = setup()
  const receipt = { id: 'm:t:9', packetAnchor: 'packet:m:t:9' }
  const packet = { id: 'm:t:2', renderType: 'redPacket' }
  state.allMessages.value = { chat: [receipt] }
  state.messagesMeta.value = { chat: { renderTypes: 'system', hasMore: true } }
  state.messageContainerRef.value.scrollTop = 320
  state.api.getChatMessagesAround = vi.fn(async () => ({ anchorId: packet.id, anchorIndex: 0, messages: [packet] }))
  state.scrollToMessageId.mockResolvedValue(true)
  await state.locatePacket(receipt)
  expect(state.api.getChatMessagesAround).toHaveBeenCalledWith(expect.objectContaining({ username: 'chat', anchor_id: receipt.packetAnchor }))
  expect(state.searchContext.value.kind).toBe('packet')
  expect(state.flashMessage).toHaveBeenCalledWith(packet.id)
  state.messageContainerRef.value.scrollTop = 0
  await state.returnFromPacket()
  expect(state.allMessages.value.chat).toEqual([receipt])
  expect(state.messagesMeta.value.chat.renderTypes).toBe('system')
  expect(state.messageContainerRef.value.scrollTop).toBe(320)
  expect(state.searchContext.value.active).toBe(false)
  expect(state.flashMessage).toHaveBeenLastCalledWith(receipt.id)
})
