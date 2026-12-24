import { expect, it } from 'vitest'
import { createMessageNormalizer } from '../lib/chat/message-normalizer'

it.each([
  ['收到', '收到'],
  ['可以', '可以改到周六\n第二行'],
  ['好', '好像不行'],
  ['第一行\n回复', '第一行\n原文']
])('保留回复 %s 所引用的完整原文', (content, quoteContent) => {
  const normalize = createMessageNormalizer({})
  const result = normalize({ renderType: 'quote', content, quoteContent })
  expect(result.quoteContent).toBe(quoteContent)
})
