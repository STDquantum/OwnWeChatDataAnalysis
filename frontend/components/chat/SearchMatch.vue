<template>
  <template v-for="(part, i) in preview.parts" :key="i">
    <button v-if="part.fold && !expanded.has(i)" type="button"
            class="rounded bg-slate-100 px-2 py-0.5 text-sm text-slate-600"
            @click.stop="expanded.add(i)">{{ part.host }}… <span v-if="part.match" class="hit">{{ part.match }}… </span>展开链接</button>
    <template v-else>
      <span v-for="(chunk, j) in part.chunks" :key="j"
            :class="{ hit: chunk.hit }">{{ chunk.text }}</span>
      <button v-if="part.fold" class="ml-1 text-sm text-emerald-700" @click.stop="expanded.delete(i)">收起链接</button>
    </template>
  </template>
  <button v-if="preview.shortened || full" type="button" class="ml-2 text-sm text-emerald-700"
          @click.stop="full = !full">{{ full ? '收起全文' : '展开全文' }}</button>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
const props = defineProps({ text: String, query: String, compact: Boolean })
const expanded = ref(new Set())
const full = ref(false)
watch(() => [props.text, props.query], () => { full.value = false })
watch(() => [props.text, props.query, full.value], () => expanded.value.clear())
const urlPattern = /(https?:\/\/[^\s<>"，。！？、）]+)/gi
const preview = computed(() => {
  const text = props.text || ''
  const needle = props.query.toLowerCase().replace(/\s/g, '')
  // Map normalized matches back to the original text without interpreting HTML.
  const offsets = []
  let normalized = ''
  for (let i = 0; i < text.length;) {
    const ch = String.fromCodePoint(text.codePointAt(i))
    if (!/\s/.test(ch)) {
      normalized += ch.toLowerCase()
      while (offsets.length < normalized.length) offsets.push(i)
    }
    i += ch.length
  }
  const marks = new Uint8Array(text.length)
  for (let i = 0; needle && (i = normalized.indexOf(needle, i)) >= 0; i += needle.length) {
    const end = offsets[i + needle.length - 1]
    marks.fill(1, offsets[i], end + (text.codePointAt(end) > 65535 ? 2 : 1))
  }
  let start = 0
  let limit = text.length
  const compact = props.compact && !full.value
  if (compact) {
    const first = needle ? normalized.indexOf(needle) : -1
    const hit = first < 0 ? 0 : offsets[first]
    const last = first < 0 ? 0 : offsets[first + needle.length - 1]
    const endHit = last + (text.codePointAt(last) > 65535 ? 2 : 1)
    const boundary = /[。！？!?；;\r\n]/
    start = hit
    while (start > 0 && hit - start < 24 && !boundary.test(text[start - 1])) start--
    limit = Math.min(text.length, endHit)
    while (limit < text.length && limit - endHit < 32) {
      if (boundary.test(text[limit++])) break
    }
    for (const match of text.matchAll(urlPattern)) {
      const end = match.index + match[0].length
      if (match.index < start && start < end) start = match.index
      if (match.index < limit && limit < end) limit = end
    }
    if (/[\uDC00-\uDFFF]/.test(text[start])) start--
    if (/[\uDC00-\uDFFF]/.test(text[limit])) limit++
    while (start < limit && /\s/.test(text[start])) start++
    while (limit > start && /\s/.test(text[limit - 1])) limit--
  }
  const prefix = start > 0
  const result = text.slice(start, limit).split(urlPattern).map((value, index) => {
    const chunks = []
    const end = start + value.length
    while (start < end) {
      const from = start++
      while (start < end && marks[start] === marks[from]) start++
      const raw = text.slice(from, start)
      chunks.push({ text: compact ? raw.replace(/\s+/g, ' ') : raw, hit: !!marks[from] })
    }
    const fold = index % 2 && value.length > 58
    return { chunks, fold, match: chunks.find(c => c.hit)?.text, host: value.split('/')[2]?.slice(0, 36) }
  })
  if (prefix) result[0].chunks.unshift({ text: '…' })
  if (limit < text.length) result.at(-1).chunks.push({ text: '…' })
  return { parts: result, shortened: prefix || limit < text.length }
})
</script>

<style scoped>
.hit { color: #079953; font-weight: 600; }
strong .hit { font-weight: inherit; }
</style>
