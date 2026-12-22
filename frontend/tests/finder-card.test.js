import { mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import { describe, expect, it } from 'vitest'
import LinkCard from '~/components/chat/LinkCard.vue'

describe('视频号卡片', () => {
  it.each(['finder', 'cover'])('在应用内查看完整封面 (%s)', async variant => {
    const wrapper = mount(LinkCard, { props: {
      linkType: 'finder', variant, href: 'https://example.org/update', preview: '/cover.jpg',
      heading: '演出', abstract: '演出', from: '小林', sharedAt: '2026-12-22 16:46'
    } })
    expect(wrapper.find('a').exists()).toBe(false)
    await wrapper.get('button').trigger('click')
    await nextTick()
    const dialog = document.querySelector('dialog')
    expect(dialog.open).toBe(true)
    expect(dialog.querySelector('.cover').getAttribute('src')).toBe('/cover.jpg')
    expect(dialog.textContent).toContain('小林')
    expect(dialog.textContent.match(/演出/g)).toHaveLength(1)
    expect(dialog.textContent).toContain('分享于 2026-12-22 16:46')
    expect(dialog.textContent).toContain('无法在此播放')
    dialog.querySelector('.cover').dispatchEvent(new Event('error'))
    await nextTick()
    expect(dialog.textContent).toContain('封面加载失败')
    dialog.querySelector('button').click()
    expect(dialog.open).toBe(false)
    wrapper.unmount()
  })

  it('没有链接或封面时仍可查看详情', async () => {
    const wrapper = mount(LinkCard, { props: { linkType: 'finder', heading: '当前微信版本不支持展示该内容' } })
    await wrapper.get('button').trigger('click')
    await nextTick()
    const dialog = document.querySelector('dialog')
    expect(dialog.textContent).toContain('暂无封面')
    expect(dialog.textContent).not.toContain('微信版本')
    wrapper.unmount()
  })
})
