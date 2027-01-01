import { mount } from '@vue/test-utils'
import { expect, it } from 'vitest'
import LivePlayback from '~/components/chat/LivePlayback.vue'

it('tries HD, restores the still, and supports retry and replay', async () => {
  const view = mount(LivePlayback, { props: { urls: ['/small', '/hd'], preview: true } })
  await view.get('video').trigger('error')
  expect(view.get('video').attributes('src')).toBe('/hd')
  await view.get('video').trigger('error')
  expect(view.find('video').exists()).toBe(false)
  await view.get('button').trigger('click')
  expect(view.get('video').attributes('src')).toBe('/small')
  await view.get('video').trigger('playing')
  expect(view.get('video').classes()).not.toContain('invisible')
  await view.get('video').trigger('ended')
  expect(view.find('video').exists()).toBe(false)
  await view.get('button').trigger('click')
  expect(view.find('video').exists()).toBe(true)
  view.unmount()
})
