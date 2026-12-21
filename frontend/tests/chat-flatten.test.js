import { mount, flushPromises } from '@vue/test-utils'
import { expect, it, vi } from 'vitest'
import { reactive } from 'vue'
import { makeFlattenConfig, useFlattenCollection } from '../lib/chat/flatten-memory'
import FlattenPane from '../components/chat/FlattenPane.vue'
import MessageItem from '../components/chat/MessageItem.vue'
import FlattenDialog from '../components/chat/FlattenDialog.vue'

const api = vi.hoisted(() => ({ listChatSessions: vi.fn(), flattenChat: vi.fn() }))
vi.mock('~/composables/useApi', () => ({ useApi: () => api }))

it('merges filtered selections, uses local inclusive dates and opens a regular message stream', async () => {
  const sessions = ['A', 'B', 'C'].map(username => ({ username, name: username }))
  api.listChatSessions.mockResolvedValue({ sessions })
  const msg = { id: 'db:t:1', username: 'A', content: '测试消息', createTime: 10 }
  const first = { messages: [msg, { id: 'db:b:2', username: 'B', createTime: 11, isSent: true, renderType: 'image', imageMd5: 'abc' }], nextCursor: [10, 'db', 'A', 1] }
  api.flattenChat.mockResolvedValueOnce(first).mockResolvedValueOnce({
    messages: [{ ...msg, id: 'db:t:2', content: '第二页' }], nextCursor: null
  })
  const w = mount(FlattenDialog, { props: { account: 'test', contacts: [], initial: 'A' } })
  await flushPromises()
  const click = name => w.findAll('button').find(b => b.text() === name).trigger('click')
  await w.get('[aria-label=展平聊天名称]').setValue('  同事  ')
  await w.get('input[type=search]').setValue('B')
  await click('全选匹配项')
  await w.get('[aria-label=开始日期]').setValue('2026-01-02')
  await w.get('[aria-label=结束日期]').setValue('2026-01-02')
  await w.get('form').trigger('submit')
  await flushPromises()
  const config = reactive(w.emitted('apply')[0][0])
  expect(config.name).toBe('同事')
  expect(api.flattenChat).not.toHaveBeenCalled()
  await click('清空')
  expect(w.get('.primary').attributes('disabled')).toBeDefined()
  w.unmount()
  const pane = mount(FlattenPane, {
    props: {
      config, apiBase: '/api', active: true,
      state: {
        privacyMode: false,
        contactProfileCardOpen: false,
        isMentionContactProfileCardForMessage: () => false,
        parseTextWithEmoji: text => [{ type: 'text', content: text }],
        onMessageAvatarMouseLeave: vi.fn(),
        onAvatarError: vi.fn()
      }
    },
    global: {
      directives: { chatLazySrc: {}, chatMediaPerf: {} },
      stubs: { ErrorNotice: true }
    }
  })
  await flushPromises()
  expect(api.flattenChat.mock.calls[0][0]).toEqual({
    account: 'test', usernames: ['A', 'B'], cursor: null,
    start: +new Date(2026, 0, 2) / 1000, end: +new Date(2026, 0, 3) / 1000
  })
  expect(pane.text()).toContain('测试消息')
  config.sources.set('A', { username: 'A', name: '新备注' })
  await flushPromises()
  expect(pane.text()).toContain('新备注')
  const items = pane.findAllComponents(MessageItem)
  expect(items).toHaveLength(2)
  expect(items[0].get('[title="定位到原聊天"]').text()).not.toContain('· 我')
  expect(items[1].get('[title="定位到原聊天"]').text()).toContain('· 我')
  config.selfNickname = '我的微信昵称'
  await flushPromises()
  expect(items[1].get('[title="定位到原聊天"]').text()).toContain('· 我的微信昵称')
  expect(items[0].get('[title="定位到原聊天"]').text()).not.toContain('我的微信昵称')
  expect(items[1].props('message').imageUrl).toContain('username=B')
  expect(items[1].find('.flex-row-reverse').exists()).toBe(true)
  await pane.get('.message-list-status button').trigger('click')
  await flushPromises()
  expect(api.flattenChat.mock.calls[1][0].cursor).toEqual(first.nextCursor)
  expect(pane.text()).toContain('第二页')
  expect(pane.text()).toContain('测试消息')
  await pane.get('[title="定位到原聊天"]').trigger('click')
  expect(pane.emitted('locate')[0][0]).toMatchObject(msg)
  expect(pane.emitted('locate')[0][0].conversationName).toBe('新备注')
  await pane.get('.chat-header button').trigger('click')
  expect(pane.emitted('edit')).toHaveLength(1)
  pane.unmount()
})

it('restores the account, date range and visible message directly from its saved batch', async () => {
  const cursor = [10, 'message.db', 'A', 42]
  const position = { cursors: [null, cursor], id: 'db:t:43', offset: -12 }
  localStorage.setItem('chat:flatten:v1:first', JSON.stringify({
    account: 'first', usernames: ['A'], active: true, startDate: '2026-01-01', endDate: '',
    position
  }))
  const collection = useFlattenCollection()
  collection.restore('other', [], true)
  expect(collection.items.value).toHaveLength(0)
  collection.restore('first', [{ username: 'A', name: '新备注' }], true)
  const config = collection.current.value
  expect(config).toMatchObject({ name: '展平聊天', startDate: '2026-01-01', end: null, position })
  expect(localStorage.getItem('chat:flatten:v1:first')).toBeNull()
  expect(config.sources.get('A').name).toBe('新备注')
  api.flattenChat.mockReset().mockResolvedValue({
    messages: [{ id: position.id, username: 'A', createTime: 11 }], nextCursor: null
  })
  const pane = mount(FlattenPane, {
    props: { config, active: true, apiBase: '/api', state: {} },
    global: { stubs: { MessageItem: { template: '<div data-msg-id="db:t:43" />' } } }
  })
  const el = pane.get('.message-list').element
  Object.defineProperty(el, 'clientHeight', { value: 500 })
  await flushPromises()
  expect(api.flattenChat.mock.calls[0][0].cursor).toEqual(cursor)
  expect(el.scrollTop).toBe(12)
  pane.get('[data-msg-id]').element.getBoundingClientRect = () => ({ top: -20, bottom: 30 })
  window.dispatchEvent(new Event('pagehide'))
  expect(pane.emitted('position')[0][1]).toEqual({ ...position, offset: -20 })
  pane.unmount()
})

it('keeps multiple entries independent when switching, renaming, changing filters and deleting', () => {
  const open = () => {
    const collection = useFlattenCollection()
    collection.restore('multi', [], true)
    return collection
  }
  const make = (name, user, date) => ({
    ...makeFlattenConfig('multi', [user], date, '', new Map()), name
  })
  const a = open()
  a.apply(make('家人', 'A', '2026-02-01'))
  const first = a.current.value
  a.apply(make('同事', 'B', '2026-03-01'))
  const second = a.current.value
  const bookmark = { cursors: [null], id: 'first-message', offset: -41 }
  a.remember(first, bookmark)
  a.remember(second, { ...bookmark, id: 'second-message' })
  a.select(first)
  a.apply(make('家庭', 'A', '2026-02-01'), first)
  const b = open()
  expect(b.current.value).toMatchObject({ name: '家庭', usernames: ['A'], startDate: '2026-02-01', position: bookmark })
  expect(b.items.value[0]).toMatchObject({ name: '同事', usernames: ['B'], startDate: '2026-03-01', position: { id: 'second-message' } })
  const old = b.current.value
  b.apply(make('家庭', 'C', ''), old)
  b.remember(old, bookmark)
  expect(open().current.value.position).toBeUndefined()
  b.remove(b.current.value)
  const c = open()
  expect(c.items.value).toHaveLength(1)
  expect(c.current.value.position.id).toBe('second-message')
  c.remove(c.current.value)
  expect(open().items.value).toHaveLength(0)
})

it('rejects duplicate names and confirms deletion of only the edited view', async () => {
  const config = { ...makeFlattenConfig('test', ['A'], '', '', new Map()), id: 'one', name: '家人' }
  api.listChatSessions.mockResolvedValue({ sessions: [] })
  const w = mount(FlattenDialog, { props: {
    account: 'test', contacts: [], config, items: [config, { id: 'two', name: '同事' }]
  } })
  await flushPromises()
  const name = w.get('[aria-label=展平聊天名称]')
  expect(name.element.value).toBe('家人')
  await name.setValue(' 同事 ')
  await w.get('form').trigger('submit')
  expect(w.emitted('apply')).toBeUndefined()
  expect(w.get('[role=alert]').text()).toContain('同名')
  await w.get('.remove').trigger('click')
  expect(w.emitted('remove')).toBeUndefined()
  await w.get('.remove').trigger('click')
  expect(w.emitted('remove')).toHaveLength(1)
  w.unmount()
})

it('creates a unique automatic name without requiring typing', async () => {
  const w = mount(FlattenDialog, { props: {
    account: 'test', initial: 'A', contacts: [{ username: 'A' }], items: [{ id: '1', name: '展平聊天 1' }]
  } })
  await flushPromises()
  expect(w.get('.primary').element.disabled).toBe(false)
  await w.get('form').trigger('submit')
  expect(w.emitted('apply')[0][0].name).toBe('展平聊天 2')
  w.unmount()
})

it('scopes toolbar requests to the selected chats and leaves the normal bookmark alone', async () => {
  const config = makeFlattenConfig('acct', ['A', 'g@chatroom'], '2026-01-01', '2026-01-15', new Map())
  const state = { messageTypeFilterOptions: [{ value: 'all', label: '全部' }, { value: 'image', label: '图片' }],
    openExportModal: vi.fn() }
  const page = { messages: [], nextCursor: null }
  api.flattenChat.mockReset().mockResolvedValue(page)
  const pane = mount(FlattenPane, { props: { config, active: true, apiBase: '/api', state },
    global: { stubs: { GroupMembersSidebar: { props: ['username'], template: '<aside>{{ username }}</aside>' } } } })
  const tool = title => pane.get('[title="' + title + '"]').trigger('click')
  const last = () => api.flattenChat.mock.calls.at(-1)[0]
  await flushPromises()
  await tool('刷新消息')
  await flushPromises()
  expect(api.flattenChat).toHaveBeenCalledTimes(2)
  await tool('搜索聊天记录 (Ctrl+F)')
  await pane.get('input[type=search]').setValue('测试')
  api.flattenChat.mockResolvedValueOnce({ messages: [], nextCursor: [3, 'db', 'A', 2] })
  await pane.get('form').trigger('submit')
  await flushPromises()
  expect(last()).toMatchObject({ account: 'acct', usernames: config.usernames, cursor: [3, 'db', 'A', 2], keyword: '测试' })
  await tool('按日期定位')
  await pane.get('input[type=date]').setValue('2026-01-06')
  await flushPromises()
  expect(last().start).toBe(+new Date(2026, 0, 6) / 1000)
  await pane.get('.message-filter-select').setValue('image')
  await flushPromises()
  expect(last().render_type).toBe('image')
  await tool('查看图片和视频资源')
  await flushPromises()
  expect(last().render_type).toBe('media')
  await tool('语音转文字')
  await flushPromises()
  expect(last().render_type).toBe('voice')
  await tool('从第一条消息开始阅读')
  await flushPromises()
  expect(last()).toEqual({ account: 'acct', usernames: config.usernames, start: config.start, end: config.end, cursor: null })
  await tool('导出聊天记录')
  await pane.findAll('button').find(b => b.text().includes('按原会话导出')).trigger('click')
  expect(state.openExportModal).toHaveBeenCalledWith({ flatten: config })
  await tool('更多（会话与群成员）')
  await pane.get('[aria-label=查看群成员]').setValue('g@chatroom')
  expect(pane.get('aside').text()).toBe('g@chatroom')
  pane.unmount()
})

it('transcribes across pages using the exact server IDs and the flattened account', async () => {
  const { runFlattenTask } = await import('../lib/chat/flatten-tools')
  const config = makeFlattenConfig('acct', ['A', 'B'], '', '', new Map())
  const service = {
    getVoiceTranscriptionStatus: async () => ({ available: true }),
    flattenChat: vi.fn().mockResolvedValueOnce({ messages: [{ serverIdStr: '9876543210987654321' }], nextCursor: [10, 'db', 'A', 3] })
      .mockResolvedValueOnce({ messages: [{ serverIdStr: '9' }], nextCursor: null }),
    transcribeChatVoice: vi.fn().mockResolvedValue({ text: '你好' })
  }
  const transcript = vi.fn()
  await runFlattenTask(service, config, {}, 'voice', new AbortController().signal, vi.fn(), transcript)
  expect(service.transcribeChatVoice).toHaveBeenCalledWith({ account: 'acct', server_id: '9876543210987654321' })
  expect(transcript).toHaveBeenCalledTimes(2)
})

it('combines all matching pages into one chronological download', async () => {
  const { runFlattenTask } = await import('../lib/chat/flatten-tools')
  const config = makeFlattenConfig('acct', ['A', 'B'], '', '', new Map())
  config.name = '项目讨论'
  const service = { flattenChat: vi.fn()
    .mockResolvedValueOnce({ messages: [{ username: 'A', createTime: 1, content: '消息甲' }], nextCursor: [1, 'db', 'A', 1] })
    .mockResolvedValueOnce({ messages: [{ username: 'B', createTime: 2, content: '消息乙' }], nextCursor: null }) }
  const url = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:export')
  const download = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
  try {
    await runFlattenTask(service, config, {}, 'text', new AbortController().signal, vi.fn(), vi.fn())
    expect(download).toHaveBeenCalledTimes(1)
    expect(download.mock.contexts[0].download).toBe('项目讨论.txt')
    expect(await url.mock.calls[0][0].text()).toMatch(/【A】.*消息甲.*【B】.*消息乙/s)
  } finally {
    download.mockRestore()
    url.mockRestore()
  }
})
