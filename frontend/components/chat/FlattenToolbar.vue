<template>
  <div class="chat-header gap-2 shrink-0 flex-wrap" style="height:auto; min-height:56px; padding-block:6px">
    <div class="flex items-center gap-2 min-w-0 flex-1" style="min-width: min(145px, 100%)">
      <h2 class="chat-header-title text-base font-medium truncate" :class="{ 'privacy-blur': privacy }">{{ config.name }}</h2>
      <button class="header-btn-icon shrink-0" title="编辑展平聊天" aria-label="编辑展平聊天" @click="emit('edit')"><Pencil :size="15" /></button>
      <span class="message-sender-name truncate text-xs" :title="config.range">{{ config.usernames.length }} 个会话 · {{ config.range }}</span>
    </div>
    <div class="ml-auto flex items-center flex-wrap gap-1">
      <button v-for="tool in tools" :key="tool.id" class="header-btn-icon" :title="tool.title" :aria-label="tool.title"
        :class="{ 'header-btn-icon-active': panel === tool.id || type === tool.id }" @click="activate(tool.id)">
        <component :is="tool.icon" :size="16" />
      </button>
      <select class="message-filter-select" :value="type" aria-label="筛选消息类型" title="筛选消息类型" @change="setType($event.target.value)">
        <option v-for="opt in state.messageTypeFilterOptions" :key="opt.value" :value="opt.value">{{ opt.label }}</option>
        <option value="media">图片和视频</option>
      </select>
      <button class="header-btn-icon" title="更多（会话与群成员）" aria-label="更多（会话与群成员）" @click="activate('more')"><Ellipsis :size="20" /></button>
    </div>
  </div>
  <div v-if="panel || filtered || task || status" class="tools flex flex-wrap items-center gap-3 px-4 py-2 text-xs border-b">
    <form v-if="panel === 'search'" class="flex items-center gap-2" @submit.prevent="keyword = draft.trim()">
      <input ref="searchInput" v-model="draft" type="search" aria-label="搜索展平聊天" placeholder="搜索消息、标题或发送者">
      <button>搜索</button>
    </form>
    <label v-if="panel === 'date'">从这一天开始
      <input v-model="date" type="date" :min="config.startDate" :max="config.endDate" aria-label="按日期定位">
    </label>
    <template v-if="panel === 'export' && !task">
      <button @click="run('text')">按时间合并导出 TXT（当前筛选）</button>
      <button @click="state.openExportModal({ flatten: config })">按原会话导出（全部所选会话及日期）</button>
    </template>
    <template v-if="panel === 'voice' && !task">
      <span>可逐条转文字，或批量处理当前范围的语音</span>
      <button @click="run('voice')">批量转文字</button>
    </template>
    <template v-if="panel === 'more'">
      <span>{{ config.usernames.length }} 个会话 · {{ config.range }}</span>
      <select aria-label="查看群成员" :value="group" :class="{ 'privacy-blur': privacy }" @change="emit('group', $event.target.value)">
        <option value="">{{ groups.length ? '选择群聊查看群成员' : '当前没有群聊' }}</option>
        <option v-for="g in groups" :key="g" :value="g">{{ config.sources.get(g)?.name || g }}</option>
      </select>
      <button @click="emit('edit')">管理会话和日期</button>
    </template>
    <span v-if="keyword" class="max-w-40 truncate">关键词「{{ keyword }}」</span>
    <span v-if="date && panel !== 'date'">{{ date }} 起</span>
    <span v-if="status" role="status">{{ status }}</span>
    <button v-if="task" @click="task.abort()">停止</button>
    <button v-if="filtered" @click="clear">清除筛选</button>
    <button v-if="panel || (status && !task)" class="ml-auto" aria-label="关闭工具" @click="close"><X :size="15" /></button>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, ref, shallowRef, unref, watch } from 'vue'
import { ArrowUpToLine, RefreshCcw, Download, Mic, Image, Search, CalendarDays, Ellipsis, Pencil, X } from '@lucide/vue'
import { useApi } from '~/composables/useApi'
import { runFlattenTask } from '~/lib/chat/flatten-tools'

const props = defineProps({ config: Object, state: Object, group: String })
const emit = defineEmits(['edit', 'group', 'query', 'refresh', 'first', 'transcript'])
const api = useApi()
const tools = [
  { id: 'first', title: '从第一条消息开始阅读', icon: ArrowUpToLine },
  { id: 'refresh', title: '刷新消息', icon: RefreshCcw },
  { id: 'export', title: '导出聊天记录', icon: Download },
  { id: 'voice', title: '语音转文字', icon: Mic },
  { id: 'media', title: '查看图片和视频资源', icon: Image },
  { id: 'search', title: '搜索聊天记录 (Ctrl+F)', icon: Search },
  { id: 'date', title: '按日期定位', icon: CalendarDays }
]
const groups = computed(() => props.config.usernames.filter(id => id.endsWith('@chatroom')))
const privacy = computed(() => unref(props.state.privacyMode))
const panel = ref('')
const searchInput = ref()
const draft = ref('')
const keyword = ref('')
const type = ref('all')
const date = ref('')
const task = shallowRef(null)
const status = ref('')
const filtered = computed(() => type.value !== 'all' || !!keyword.value || !!date.value)
const query = computed(() => ({
  ...(type.value === 'all' ? {} : { render_type: type.value }),
  ...(keyword.value ? { keyword: keyword.value } : {}),
  ...(date.value ? { start: new Date(date.value + 'T00:00:00').getTime() / 1000 } : {})
}))
let goingFirst = false
watch(query, value => {
  if (!goingFirst) emit('query', value)
})
function close() {
  panel.value = ''
  emit('group', '')
  if (!task.value) status.value = ''
}
function clear() {
  type.value = 'all'
  draft.value = keyword.value = date.value = ''
  close()
}
function openSearch() {
  panel.value = 'search'
  emit('group', '')
  nextTick(() => searchInput.value?.focus())
}
function setType(value) {
  if (panel.value === 'voice' && value !== 'voice') close()
  type.value = value
}
function activate(id) {
  if (id === 'refresh') return emit('refresh')
  if (id === 'first') {
    goingFirst = true
    clear()
    nextTick(() => {
      goingFirst = false
      emit('first')
    })
    return
  }
  const previous = panel.value
  close()
  if (id === 'media') return setType(type.value === 'media' ? 'all' : 'media')
  if (id === 'voice') {
    setType(previous === id ? 'all' : 'voice')
    if (previous !== id) props.state.refreshVoiceTranscriptionStatus?.()
  }
  if (previous === id) return
  if (id === 'search') return openSearch()
  panel.value = id
}
async function run(kind) {
  if (task.value) return
  const controller = new AbortController()
  task.value = controller
  status.value = '正在读取…'
  try {
    await runFlattenTask(api, props.config, query.value, kind, controller.signal,
      text => { status.value = text }, (id, text) => emit('transcript', id, text))
  } catch (err) {
    status.value = controller.signal.aborted ? '已停止' : err.message || '处理失败'
  } finally {
    task.value = null
  }
}
onBeforeUnmount(() => task.value?.abort())
defineExpose({ openSearch, close })
</script>

<style scoped>
.tools { border-color: var(--session-list-border); color: var(--text-primary); background: var(--bg-secondary); }
.tools input, .tools select { border: 1px solid var(--session-list-border); border-radius: 5px; padding: 5px 8px; max-width: 220px; background: var(--bg-secondary); }
.tools button { color: #059669; cursor: pointer; }
.tools button:hover { text-decoration: underline; }
</style>
