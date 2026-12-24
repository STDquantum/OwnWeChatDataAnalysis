import { mount } from '@vue/test-utils'
import { expect, it } from 'vitest'
import { createMessageNormalizer } from '~/lib/chat/message-normalizer'
import MessageItem from '~/components/chat/MessageItem.vue'

it.each([false, true])('renders pat emoji with segmented=%s', (segmented) => {
  const suffix = '[烟花][炸弹][爆竹][庆祝]🎉[未知]'
  const message = { id: '2', renderType: 'system', content: '我拍了拍小明' + suffix }
  if (segmented) message.systemSegments = [{ text: '我拍了拍' }, { text: '小明', username: 'wxid_a' }, { text: suffix }]
  const wrapper = mount(MessageItem, {
    props: { message, state: { privacyMode: false, highlightMessageId: '', highlightServerIdStr: '' } },
    global: { directives: { chatLazySrc: () => {}, chatMediaPerf: () => {} } }
  })
  expect(wrapper.get('img').attributes('src')).toBe('/wxemoji/new/Fireworks.png')
  expect(wrapper.findAll('img').map(img => img.attributes('alt'))).toEqual(['[烟花]', '[炸弹]', '[爆竹]', '[庆祝]'])
  expect(wrapper.text()).toBe('我拍了拍小明🎉[未知]')
  wrapper.unmount()
})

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
