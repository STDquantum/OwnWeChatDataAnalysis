import { mount } from '@vue/test-utils'
import { afterEach, expect, it } from 'vitest'
import PaymentCard from '../components/chat/PaymentCard.vue'
import MessageContent from '../components/chat/MessageContent.vue'
import { createMessageNormalizer } from '../lib/chat/message-normalizer'

let wrapper
afterEach(() => wrapper?.unmount())

async function openCard(message) {
  wrapper = mount(MessageContent, {
    props: { message: createMessageNormalizer({})(message), state: { privacyMode: false } },
    global: { stubs: { ErrorNotice: true }, directives: { chatLazySrc: () => {}, chatMediaPerf: () => {} } },
    attachTo: document.body
  })
  await wrapper.get('button').trigger('click')
  const dialog = document.querySelector('dialog')
  expect(dialog.open).toBe(true)
  return dialog
}

it('shows each share and the exact sum, then closes', async () => {
  const dialog = await openCard({
    renderType: 'groupCollection', content: '聚餐', collectionDetail: '2人 · 合计 ¥45.67',
    paymentDetails: { people: [{ displayName: '小林', cents: 350 }, { username: 'user2', cents: 4217 }] }
  })
  expect(wrapper.text()).toContain('2人 · 合计 ¥45.67')
  expect([...dialog.querySelectorAll('li')].map(row => row.textContent)).toEqual(['小林¥3.50', 'user2¥42.17'])
  expect(dialog.textContent).toContain('合计 ¥45.67')
  dialog.querySelector('button').click()
  expect(dialog.open).toBe(false)
})

it('does not convert the title to an amount when the list is missing', async () => {
  const dialog = await openCard({ renderType: 'groupCollection', content: '180' })
  expect(dialog.textContent).toContain('没有可用的分摊名单')
  expect(dialog.textContent).not.toContain('¥')
})

it('distinguishes an exclusive recipient from a claim', async () => {
  const dialog = await openCard({
    renderType: 'redPacket', content: '恭喜发财',
    paymentDetails: { count: 1, people: [{ displayName: '小林' }] }
  })
  expect(dialog.textContent).toContain('专属接收人小林')
  expect(dialog.textContent).toContain('发出个数1 个')
  expect(dialog.textContent).not.toContain('已领取')
})

it('keeps a plain packet static', () => {
  wrapper = mount(PaymentCard, { props: { message: { renderType: 'redPacket', content: '恭喜发财' } } })
  expect(wrapper.find('button').exists()).toBe(false)
})

it('does not open a list of members in privacy mode', () => {
  wrapper = mount(PaymentCard, { props: { privacyMode: true, message: { renderType: 'groupCollection' } } })
  expect(wrapper.find('button').exists()).toBe(false)
})

it.each(['已被接收', '已收款'])('keeps the original direction beside %s', status => {
  const people = [
    { role: 'payer', displayName: '小林' },
    { role: 'receiver', displayName: '小陈' }
  ]
  const message = createMessageNormalizer({})({
    renderType: 'transfer', paySubType: '3', transferStatus: status, paymentDetails: { people },
    senderDisplayName: status === '已收款' ? '小陈' : '小林'
  })
  const state = {
    privacyMode: false, getTransferTitle: msg => msg.transferStatus,
    isTransferReturned: () => false, isTransferOverdue: () => false
  }
  wrapper = mount(MessageContent, {
    props: { message, state },
    global: { stubs: { ErrorNotice: true }, directives: { chatLazySrc: () => {}, chatMediaPerf: () => {} } }
  })
  expect(wrapper.get('.wechat-transfer-direction').text()).toBe('小林 → 小陈')
  expect(wrapper.get('.wechat-transfer-status').text()).toBe(status)
})

it('uses the correct chat cover, opens the portrait and falls back on image errors', async () => {
  const covers = { sent: 'sent.png', received: 'received.png', portrait: 'full.jpg', detail: 'detail.jpg' }
  const dialog = await openCard({ renderType: 'redPacket', content: '元宵快乐', paymentDetails: { covers } })
  expect(wrapper.get('.packet-banner').attributes('src')).toBe('/api/chat/media/proxy_image?url=received.png')
  const portrait = () => dialog.querySelector('.packet-portrait')
  expect(portrait().src).toContain('full.jpg')
  portrait().dispatchEvent(new Event('error'))
  await wrapper.vm.$nextTick()
  expect(portrait().src).toContain('detail.jpg')
  portrait().dispatchEvent(new Event('error'))
  await wrapper.vm.$nextTick()
  expect(portrait()).toBeNull()
  await wrapper.get('.packet-banner').trigger('error')
  expect(wrapper.get('.packet-banner').attributes('src')).toContain('sent.png')
  await wrapper.get('.packet-banner').trigger('error')
  expect(wrapper.find('.custom-packet').exists()).toBe(false)
  expect(wrapper.text()).toContain('元宵快乐')
})

it('does not request private covers while privacy mode is active', async () => {
  const message = createMessageNormalizer({})({
    renderType: 'redPacket', isSent: true, paymentDetails: { covers: { sent: 'sent.png', received: 'received.png' } }
  })
  wrapper = mount(PaymentCard, { props: { message, privacyMode: true } })
  expect(wrapper.find('.packet-banner').exists()).toBe(false)
  await wrapper.setProps({ privacyMode: false })
  expect(wrapper.get('.packet-banner').attributes('src')).toContain('sent.png')
})

it('makes only the linked packet clickable and preserves the text after it', async () => {
  const { default: MessageItem } = await import('../components/chat/MessageItem.vue')
  const message = createMessageNormalizer({})({
    renderType: 'system', content: '小林领取了你的红包，你的红包已被领完', packetAnchor: 'packet:m:t:9'
  })
  let clicked
  wrapper = mount(MessageItem, { global: { directives: { chatLazySrc: () => {}, chatMediaPerf: () => {} } }, props: { message, state: {
    privacyMode: false, highlightMessageId: '', highlightServerIdStr: '', locatePacket: m => { clicked = m.packetAnchor }
  } } })
  expect(wrapper.text()).toContain(message.content)
  expect(wrapper.get('button').text()).toBe('红包')
  await wrapper.get('button').trigger('click')
  expect(clicked).toBe(message.packetAnchor)
})
