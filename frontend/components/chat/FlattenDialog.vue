<template>
  <dialog ref="dialog" aria-label="展平聊天" @cancel.prevent="emit('close')" @keydown.esc.stop>
    <header class="flex items-center gap-4 px-5 py-3 border-b">
      <h2 class="font-semibold text-base">{{ config ? '编辑' : '新建' }}展平聊天</h2>
      <span class="text-xs muted">本地记录 · 时间从早到晚</span>
      <button class="ml-auto" @click="emit('close')">关闭</button>
    </header>
    <form class="flex flex-col flex-1 min-h-0 p-4 gap-3" @submit.prevent="apply">
      <label class="flex items-center gap-3">
        名称（选填）
        <input v-model="name" class="flex-1" maxlength="50" aria-label="展平聊天名称" :placeholder="'留空自动命名为「' + suggestedName + '」'">
      </label>
      <p v-if="duplicate" role="alert" class="text-red-500 text-xs">已经有同名的展平聊天，请换个名称。</p>
      <div class="flex items-center flex-wrap gap-2">
        <input v-model="start" type="date" aria-label="开始日期">
        <span class="muted">至</span>
        <input v-model="end" type="date" aria-label="结束日期">
        <button type="button" @click="start = end = ''">不限日期</button>
      </div>
      <p v-if="invalid" role="alert" class="text-red-500">结束日期不能早于开始日期</p>
      <p v-else class="muted text-xs">日期留空时不限时间，结束日期包含当天。</p>
      <input v-model.trim="search" type="search" placeholder="搜索会话名称或微信号" aria-label="搜索会话">
      <div class="flex items-center gap-3 text-xs">
        <button type="button" @click="selectAll">{{ search ? '全选匹配项' : '全选' }}</button>
        <button type="button" @click="selected = new Set()">清空</button>
        <span class="ml-auto muted">已选 {{ selected.size }} / {{ sessions.size }}</span>
      </div>
      <div v-if="loadingList" class="muted text-xs">正在读取会话…</div>
      <div v-else-if="listWarning" class="text-xs text-amber-600">{{ listWarning }}</div>
      <div class="overflow-y-auto flex-1">
        <label v-for="c in filtered" :key="c.username" class="flex items-center gap-2 rounded px-2 py-2 cursor-pointer hover:bg-emerald-500/10">
          <input type="checkbox" :checked="selected.has(c.username)" @change="toggle(c.username)">
          <span class="truncate" :class="{ 'privacy-blur': privacy }" :title="privacy ? '' : c.username">{{ c.name || c.username }}</span>
          <span v-if="c.isGroup" class="ml-auto text-xs muted">群</span>
        </label>
        <p v-if="!filtered.length && !loadingList" class="muted text-center">未找到会话</p>
      </div>
      <footer v-if="confirmRemove" class="flex items-center gap-3 border-t pt-3">
        <span class="text-xs">只删除这条展平聊天，保留原聊天记录。</span>
        <button type="button" class="ml-auto" @click="confirmRemove = false">取消</button>
        <button type="button" class="remove" @click="emit('remove')">确认删除</button>
      </footer>
      <footer v-else class="flex items-center gap-4 border-t pt-3">
        <button v-if="config" type="button" class="remove" @click="confirmRemove = true">删除展平聊天</button>
        <span v-else class="muted text-xs">结果将在左侧会话列表中显示</span>
        <button class="primary ml-auto" :disabled="duplicate || !selected.size || invalid || loadingList">{{ config ? '保存修改' : '创建' }}</button>
      </footer>
    </form>
  </dialog>
</template>

<script setup>
import { computed, onMounted, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { useApi } from '~/composables/useApi'
import { makeFlattenConfig } from '~/lib/chat/flatten-memory'

const props = defineProps({ account: String, contacts: Array, initial: String, privacy: Boolean, config: Object, revision: Number, items: Array })
const emit = defineEmits(['close', 'apply', 'remove'])
const name = ref(props.config?.name || '')
const suggestedName = computed(() => {
  const taken = new Set(props.items?.map(item => item.name))
  let n = 1
  while (taken.has('展平聊天 ' + n)) n++
  return '展平聊天 ' + n
})
const confirmRemove = ref(false)
const duplicate = computed(() => props.items?.some(item => item.id !== props.config?.id && item.name === name.value.trim()))
const api = useApi()
const dialog = ref()
const search = ref('')
const start = ref(props.config?.startDate || '')
const end = ref(props.config?.endDate || '')
const selected = ref(new Set(props.config?.usernames || (props.initial ? [props.initial] : [])))
const sessions = shallowRef(new Map([...(props.config?.sources || []), ...props.contacts.map(c => [c.username, c])]))
const filtered = computed(() => [...sessions.value.values()].filter(c =>
  [c.name, c.username].some(v => v?.toLowerCase().includes(search.value.toLowerCase()))))
const invalid = computed(() => Boolean(start.value && end.value && start.value > end.value))
const loadingList = ref(true)
const listWarning = ref('')
const listController = new AbortController()

onMounted(() => dialog.value.showModal())
watch(() => props.revision, async (_, __, onCleanup) => {
  let stale = false
  onCleanup(() => { stale = true })
  try {
    const result = await api.listChatSessions({ account: props.account, source: 'decrypted', limit: 2000, preview: 'none', signal: listController.signal })
    if (stale) return
    const all = new Map(sessions.value)
    for (const c of result.sessions || []) if (c.username) all.set(c.username, c)
    sessions.value = all
    listWarning.value = ''
    if (result.sessions?.length >= 2000) listWarning.value = '会话列表仅加载最近 2000 个本地会话'
  } catch {
    if (!stale) listWarning.value = '未能读取完整列表，仅显示当前已加载的会话'
  } finally {
    if (!stale) loadingList.value = false
  }
}, { immediate: true })
onBeforeUnmount(() => {
  listController.abort()
})
watch(() => props.account, () => emit('close'))

function toggle(id) {
  if (selected.value.has(id)) selected.value.delete(id)
  else selected.value.add(id)
}
function selectAll() {
  for (const c of filtered.value) selected.value.add(c.username)
}
function apply() {
  if (confirmRemove.value || duplicate.value || invalid.value || !selected.value.size || loadingList.value) return
  const config = makeFlattenConfig(props.account, [...selected.value], start.value, end.value, sessions.value)
  config.name = name.value.trim() || suggestedName.value
  emit('apply', config)
}
</script>

<style scoped>
dialog { margin: auto; width: min(510px, 96vw); height: min(78vh, 720px); background: var(--bg-secondary); color: var(--text-primary); font-size: 14px; border-radius: 14px; overflow: hidden; }
dialog[open] { display: flex; flex-direction: column; }
dialog::backdrop { background: rgb(0 0 0 / .36); }
header, footer, input { border-color: var(--session-list-border); }
input:not([type=checkbox]) { border-width: 1px; padding: 6px 8px; border-radius: 6px; min-width: 0; }
input { accent-color: #059669; }
button { cursor: pointer; color: #059669; }
.remove { color: #dc2626; }
button:hover { text-decoration: underline; }
button:disabled { opacity: .45; cursor: default; text-decoration: none; }
.primary { background: #047857; color: white; padding: 7px 14px; border-radius: 7px; }
.muted { color: var(--session-list-meta); }
</style>
