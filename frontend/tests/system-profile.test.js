import { mount } from '@vue/test-utils'
import { expect, it } from 'vitest'
import { createMessageNormalizer } from '~/lib/chat/message-normalizer'
import MessageItem from '~/components/chat/MessageItem.vue'

it.each([false, true])('binds IDs to individual names with privacyMode=%s', async (privacyMode) => {
  const message = {
    id: '1', renderType: 'system', content: '同名邀请同名',
    systemSegments: [{ text: '同名', username: 'wxid_a' }, { text: '邀请' }, { text: '同名', username: 'wxid_b' }]
  }
  const state = { privacyMode, highlightMessageId: '', highlightServerIdStr: '' }
  const wrapper = mount(MessageItem, {
    props: { message: createMessageNormalizer({})(message), state },
    global: { directives: { chatLazySrc: () => {}, chatMediaPerf: () => {} } }
  })
  expect(wrapper.text()).toBe(message.content)
  const tip = () => document.body.querySelector('[role="tooltip"]')
  const parts = wrapper.findAll('span')
  expect(tip()).toBeNull()
  for (const [index, id] of [[0, 'wxid_a'], [2, 'wxid_b']]) {
    await parts[index].trigger('mouseenter', { clientX: 500, clientY: 200 })
    if (privacyMode) expect(tip()).toBeNull()
    else expect(tip().textContent.trim()).toBe(id)
    await parts[index].trigger('mouseleave')
    expect(tip()).toBeNull()
  }
  await parts[1].trigger('mouseenter')
  expect(tip()).toBeNull()
  wrapper.unmount()
})
