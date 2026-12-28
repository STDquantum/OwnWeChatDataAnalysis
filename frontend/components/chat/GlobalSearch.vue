<template>
  <button type="button" class="shrink-0 rounded border px-2 py-1 text-sm" @click="show">搜索</button>
  <Teleport to="body">
    <div v-if="open" class="fixed inset-0 z-[9999] flex items-center justify-center bg-black/40"
         @click.self="close" @keydown.esc.stop="close">
      <section role="dialog" aria-modal="true" aria-label="搜索"
               class="w-[min(90vw,720px)] max-h-[85vh] overflow-auto rounded-xl bg-white px-5 pb-5 text-slate-900 shadow-xl">
        <div class="sticky top-0 bg-white py-4">
          <header class="flex justify-between"><strong>聊天与朋友圈搜索</strong><button @click="close">关闭</button></header>
          <form class="my-3 flex gap-2" @submit.prevent="run()">
            <input ref="input" v-model="q" class="min-w-0 flex-1 rounded border p-2" placeholder="搜索消息、动态或评论" />
            <select v-model="scope" aria-label="搜索范围">
              <option value="all">全部</option><option value="chat">聊天</option><option value="sns">朋友圈</option>
            </select>
            <button class="rounded bg-emerald-700 px-3 text-white">搜索</button>
          </form>
          <p role="status" class="text-sm text-slate-500">{{ status }}</p>
          <button v-if="needsBuild" class="text-sm text-emerald-700" @click="build">构建或更新聊天索引</button>
        </div>
        <ul>
          <li v-for="row in rows" :key="row.kind + ':' + row.id"
              class="relative border-t py-3 break-words hover:bg-emerald-50 cursor-pointer"
              @click="locate(row, $event)">
            <button type="button" class="sr-only focus:not-sr-only text-emerald-700">
              {{ row.kind === 'sns' ? '查看原动态' : '定位到聊天消息' }}
            </button>
            <div class="text-sm text-slate-500">
              <b class="text-emerald-700">{{ row.kind === 'sns' ? '朋友圈' : '聊天' }}</b>
              · <strong class="font-bold"><SearchMatch :text="displayName(row)" :query="q" /></strong>
              <span v-if="row.sender && row.sender !== row.name"> · <strong class="font-bold">{{ senderName(row) }}</strong></span>
              · {{ row.time ? new Date(row.time * 1000).toLocaleString() : '' }}
            </div>
            <p class="whitespace-pre-wrap"><SearchMatch compact :text="body(row)" :query="q" /></p>
          </li>
        </ul>
        <button v-if="next !== null" class="rounded border p-2" @click="run(next)">加载更多</button>
      </section>
    </div>
  </Teleport>
</template>

<script setup>
import { computed, nextTick, ref, watch, onBeforeUnmount } from 'vue'
import SearchMatch from './SearchMatch.vue'
import { useApi } from '~/composables/useApi'
import { useApiBase } from '~/composables/useApiBase'

const props = defineProps({ account: String, contacts: Array })
const emit = defineEmits(['locate'])
const router = useRouter()
function locate(row, event) {
  if (event.detail && window.getSelection()?.toString()) return
  if (!row.id) {
    status.value = '无法定位这条记录，请重启桌面版加载新版服务'
    return
  }
  close()
  if (row.kind === 'sns') {
    router.push({ path: '/sns', query: { post: row.id, account: props.account } })
  } else {
    emit('locate', { id: row.id, username: row.name, conversationName: displayName(row) })
  }
}
const authors = ref(new Map())
const names = computed(() => {
  const map = new Map((props.contacts || []).map(c => [c.username, c.name]))
  for (const [id, name] of authors.value) {
    if (name && name !== id) map.set(id, name)
  }
  return map
})
function senderName(row) {
  const label = names.value.get(row.sender) || row.sender
  return /^wxid_/i.test(label.trim()) ? '群成员' : label
}
function displayName(row) {
  const name = names.value.get(row.name) || row.name
  if (row.kind === 'sns' && (!name || name === row.name && /^wxid_/i.test(name))) return '朋友圈用户'
  return name
}
function body(row) {
  if (row.kind !== 'sns') return row.text
  return row.text.startsWith(row.name + '\n') ? row.text.slice(row.name.length + 1) : row.text
}
const api = useApi()
const base = useApiBase()
const open = ref(false), input = ref(), q = ref(''), scope = ref('all')
const status = ref(''), needsBuild = ref(false), rows = ref([]), next = ref(null)
let timer, seq = 0

function reset() {
  ++seq
  clearTimeout(timer)
  rows.value = []
  next.value = null
  needsBuild.value = false
  status.value = ''
}
function close() {
  open.value = false
  q.value = ''
  reset()
}
function show() {
  open.value = true
  nextTick(() => input.value?.focus())
  run()
}
async function build() {
  reset()
  const id = seq
  status.value = '正在构建聊天索引…'
  try {
    await api.buildChatSearchIndex({ account: props.account, source: 'decrypted', rebuild: true })
    if (id === seq) run()
  } catch (e) {
    if (id === seq) status.value = e.message
  }
}
async function run(cursor = 0) {
  clearTimeout(timer)
  const id = ++seq
  if (!cursor) rows.value = []
  next.value = null
  status.value = '查询中…'
  try {
    if (!props.account) throw new Error('请先选择账号')
    const start = performance.now()
    const params = new URLSearchParams({ account: props.account, q: q.value, scope: scope.value, cursor })
    const r = await fetch(base + '/sns/global-search?' + params, { signal: AbortSignal.timeout(10000) })
    if (!r.ok) throw new Error('查询失败 HTTP ' + r.status)
    const d = await r.json()
    if (id !== seq) return
    needsBuild.value = d.state === 'missing' || d.stale
    if (d.state !== 'ready') {
      status.value = d.error || ({ missing: '尚未构建聊天索引', building: '正在构建聊天索引…', warming: '正在预热搜索…' })[d.state]
      if (!needsBuild.value) timer = setTimeout(() => run(cursor), 600)
      return
    }
    rows.value.push(...d.rows)
    next.value = d.next
    const info = q.value.trim() ? '已显示 ' + rows.value.length + ' 条 · ' + Math.round(performance.now() - start) + ' ms'
      : d.chats + ' 条聊天 · ' + d.posts + ' 条朋友圈'
    status.value = info + (d.refreshing ? ' · 正在后台更新聊天记录' : d.stale ? ' · 聊天库有变动，可更新索引' : '')
    if (d.refreshing && !cursor && !q.value) timer = setTimeout(() => run(), 5000)
  } catch (e) {
    if (id === seq) status.value = e.message
  }
}
watch(() => props.account, (account) => {
  close()
  authors.value = new Map()
  if (!import.meta.client || !account) return
  api.listSnsUsers({ account, limit: 5000 }).then(data => {
    if (account === props.account) authors.value = new Map(data.items.map(u => [u.username, u.displayName]))
  }).catch(() => {})
  // The empty request starts snapshot preparation without returning messages.
  timer = setTimeout(() => {
    if (!open.value) {
      fetch(base + '/sns/global-search?' + new URLSearchParams({ account }))
        .catch(() => {}) // Opening the dialog retries and reports errors.
    }
  }, 500)
}, { immediate: true })
watch([q, scope], () => {
  reset()
  if (open.value) timer = setTimeout(() => run(), 140)
})
onBeforeUnmount(close)
</script>
