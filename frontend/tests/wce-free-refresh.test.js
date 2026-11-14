import { mount } from '@vue/test-utils'
import { defineComponent, h, ref } from 'vue'
import { describe, expect, it, vi } from 'vitest'
import { useChatMessages } from '~/composables/chat/useChatMessages'
vi.mock('~/lib/server-error-logging', () => ({ reportServerError: vi.fn() }))
vi.mock('~/stores/chatAccounts', () => ({ useChatAccountsStore: () => ({ applySourceResponse: vi.fn() }) }))
function setupState(api, realtime = true, refreshSessionList) {
  let state
  const wrapper = mount(defineComponent({ setup() {
    state = useChatMessages({ api, apiBase: '/api', selectedAccount: ref('account-a'),
      selectedContact: ref({username: 'friend'}), realtimeEnabled: ref(realtime),
      realtimeStatusInfo: ref({backend:'wce_free'}), privacyMode: ref(false),
      searchContext: ref({active:false}), refreshSessionList })
    return () => h('div')
  }}))
  return {state, wrapper}
}
describe('本地实时刷新', () => {
  it('手动刷新先同步本地副本再读取消息', async () => {
    const order=[]
    const api={syncChatRealtimeMessages:vi.fn(async () => {order.push('sync')}),
      listChatMessages:vi.fn(async () => {order.push('read');return {messages:[],hasMore:false}})}
    const {state,wrapper}=setupState(api)
    await state.refreshSelectedMessages()
    expect(order).toEqual(['sync','read'])
    expect(api.syncChatRealtimeMessages).toHaveBeenCalledWith({account:'account-a',username:'friend'})
    wrapper.unmount()
  })
  it('关闭自动实时更新时仍可手动同步', async () => {
    const api={syncChatRealtimeMessages:vi.fn().mockResolvedValue({status:'success'}),
      listChatMessages:vi.fn().mockResolvedValue({messages:[],hasMore:false})}
    const {state,wrapper}=setupState(api, false)
    await state.refreshSelectedMessages()
    expect(api.syncChatRealtimeMessages).toHaveBeenCalledOnce()
    expect(api.listChatMessages).toHaveBeenCalledOnce()
    wrapper.unmount()
  })
  it('同步出错时显示失败，不把旧快照当新消息', async () => {
    const api={syncChatRealtimeMessages:vi.fn().mockRejectedValue(new Error('同步失败')),
      listChatMessages:vi.fn()}
    const {state,wrapper}=setupState(api)
    await state.refreshSelectedMessages()
    expect(state.messagesError.value).toBe('同步失败')
    expect(api.listChatMessages).not.toHaveBeenCalled()
    wrapper.unmount()
  })
  it('手动刷新消息后刷新会话列表', async () => {
    const refreshSessionList = vi.fn().mockResolvedValue()
    const api = { syncChatRealtimeMessages: vi.fn().mockResolvedValue({}),
      listChatMessages: vi.fn().mockResolvedValue({messages:[], hasMore:false}) }
    const {state, wrapper} = setupState(api, true, refreshSessionList)
    await state.refreshSelectedMessages()
    expect(refreshSessionList).toHaveBeenCalledOnce()
    wrapper.unmount()
  })
  it('空会话收到通知也重新获取消息', async () => {
    const api={listChatMessages:vi.fn().mockResolvedValue({messages:[{id:'m:1',content:'hello',renderType:'text'}]})}
    const {state,wrapper}=setupState(api)
    await state.refreshRealtimeIncremental()
    expect(api.listChatMessages).toHaveBeenCalledOnce()
    expect(state.allMessages.value.friend?.[0]?.id).toBe('m:1')
    wrapper.unmount()
  })
})
