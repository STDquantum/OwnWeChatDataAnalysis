import { flushPromises, mount } from '@vue/test-utils'
import { ref } from 'vue'
import { afterEach, expect, it, vi } from 'vitest'
import ContactProfileCard from '~/components/chat/ContactProfileCard.vue'
import { useContactProfile } from '~/composables/chat/useContactProfile'

const push = vi.fn()
vi.mock('vue-router', () => ({ useRouter: () => ({ push }) }))

let card
afterEach(() => {
  card.unmount()
  vi.unstubAllGlobals()
})

function setup(listSnsTimeline) {
  const api = {
    listSnsTimeline,
    getChatContactProfile: async ({ username }) => ({ contact: { username, alias: 'wechat' } })
  }
  vi.stubGlobal('useApiBase', () => '/api')
  vi.stubGlobal('useApi', () => api)
  const selectedAccount = ref('account')
  const state = { selectedAccount, privacyMode: false, ...useContactProfile({ api, selectedAccount }) }
  state.onMessageAvatarMouseEnter({ id: 1, senderUsername: 'alice' }, true)
  card = mount(ContactProfileCard, { props: { state }, global: { stubs: { ErrorNotice: true } } })
  return state
}

it('shows up to four recent photos, skipping covers and videos', async () => {
  const media = [1, 2, 3, 4, 5].map(n => ({ type: 2, thumb: '/api/thumb' + n, url: '/api/full' + n }))
  setup(async () => ({ timeline: [
    { username: 'alice', type: 7, media: [{ url: '/api/cover' }] },
    { username: 'alice', type: 3, media: [{ type: 2, url: '/api/article' }] },
    { username: 'alice', type: 54, media: [{ type: 6, url: '/api/video' }, ...media.slice(0, 4)] },
    { username: 'alice', type: 1, media: media.slice(4) }
  ] }))
  await flushPromises()
  expect(card.findAll('.moments-images img').map(img => img.attributes('src')))
    .toEqual(['/api/thumb1', '/api/thumb2', '/api/thumb3', '/api/thumb4'])
  await card.get('.moments-images img').trigger('error')
  expect(card.findAll('.moments-images img').map(img => img.attributes('src')))
    .toEqual(['/api/thumb2', '/api/thumb3', '/api/thumb4', '/api/thumb5'])
  await card.get('.moments-row').trigger('click')
  expect(push).toHaveBeenCalledWith({ path: '/sns', query: { username: 'alice' } })
})

it('keeps a blank clickable row when switching to a person without photos', async () => {
  let finish
  const state = setup(({ usernames }) => usernames[0] === 'alice'
    ? new Promise(resolve => { finish = resolve })
    : Promise.resolve({ timeline: [] }))
  state.selectSnsUser = vi.fn()
  state.onMessageAvatarMouseEnter({ id: 2, senderUsername: 'bob' }, true)
  await flushPromises()
  finish({ timeline: [{ username: 'alice', type: 1, media: [{ url: '/api/old' }] }] })
  await flushPromises()
  expect(card.get('.moments-row').text()).toBe('朋友圈')
  expect(card.findAll('.moments-images img')).toHaveLength(0)
  await card.get('.moments-row').trigger('click')
  expect(state.selectSnsUser).toHaveBeenCalledWith('bob')
})
