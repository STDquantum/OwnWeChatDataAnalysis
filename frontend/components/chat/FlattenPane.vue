<template>
  <div class="conversation-pane flex-1 flex flex-col min-h-0 min-w-0">
    <FlattenToolbar ref="toolbar" :config="config" :state="state" :group="group"
      @group="group = $event" @edit="emit('edit')" @query="changeQuery"
      @first="restart({}, null)" @refresh="refresh" @transcript="setTranscript" />
    <div class="flex flex-1 min-h-0">
    <div ref="timeline" class="message-list flex-1 overflow-y-auto p-4 min-h-0 min-w-0" @scroll="scroll">
      <div v-if="first > 0" class="text-center mb-4">
        <button class="message-list-load-more text-xs" :disabled="busy" @click="load(first - 1)">加载更早的消息</button>
      </div>
      <div v-for="page in pages" :key="page.index" :data-page="page.index">
        <div v-if="filters.render_type === 'media'" class="grid gap-3" style="grid-template-columns:repeat(auto-fill,minmax(145px,1fr))">
          <div v-for="{message,hit} in page.items" :key="message.id" :class="{ 'privacy-blur': state.privacyMode?.value }">
            <button class="relative w-full aspect-square bg-black/10 rounded-md overflow-hidden" :title="message.fullTime"
              :disabled="message.renderType === 'video' ? !message.videoUrl : !message.imageUrl" @click="previewMedia(message)">
              <img v-if="message.videoThumbUrl || message.imageUrl" loading="lazy" class="w-full h-full object-cover"
                :src="message.videoThumbUrl || message.imageUrl" :alt="message.sourceName">
              <span v-if="message.renderType === 'video'" class="absolute inset-0 grid place-items-center text-white bg-black/20">{{ message.videoUrl ? '▶' : '视频不可用' }}</span>
              <span v-else-if="!message.imageUrl">暂无缩略图</span>
            </button>
            <button class="block max-w-full truncate text-xs message-sender-name" title="定位到原聊天" @click="emit('locate', hit)">{{ message.sourceName }} ↗</button>
          </div>
        </div>
        <template v-else>
        <MessageItem v-for="item in page.items" :key="item.message.id"
          :message="item.message" :state="item.state" @locate="emit('locate', item.hit)" />
        </template>
      </div>
      <div class="message-list-status text-center text-xs py-3">
        <span v-if="busy">正在合并聊天记录…</span>
        <button v-else-if="error" class="text-red-500" @click="load(failedIndex)">{{ error }} · 点击重试</button>
        <button v-else-if="hasMore" @click="load(last + 1)">继续下滑加载更多</button>
        <span v-else>{{ pages.some(p => p.items.length) ? '已显示至最后一条消息' : '没有符合条件的消息' }}</span>
      </div>
    </div>
    <GroupMembersSidebar v-if="group" :key="group" :account="account" :username="group" :state="state" :privacy-mode="state.privacyMode?.value" />
    </div>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, shallowRef, watch } from 'vue'
import { useApi } from '~/composables/useApi'
import MessageItem from './MessageItem.vue'
import FlattenToolbar from './FlattenToolbar.vue'
import GroupMembersSidebar from './GroupMembersSidebar.vue'
import { readFlattenPage } from '~/lib/chat/flatten-tools'
import { createMessageNormalizer } from '~/lib/chat/message-normalizer'
import { formatTimeDivider } from '~/lib/chat/formatters'

const props = defineProps({ config: Object, state: Object, apiBase: String, active: Boolean, revision: Number })
const emit = defineEmits(['edit', 'locate', 'position'])
const api = useApi()
const timeline = ref()
const toolbar = ref()
const group = ref('')
const filters = ref({})
const pages = shallowRef([])
const first = computed(() => pages.value[0]?.index ?? 0)
const last = computed(() => pages.value.at(-1)?.index ?? -1)
const hasMore = computed(() => !!pages.value.at(-1)?.nextCursor)
let saved = props.config.position
let cursors = saved?.cursors.slice() || [null]
let controller = new AbortController()
const busy = ref(false)
const error = ref('')
let failedIndex = 0
const { account, sources } = props.config
const accountNickname = computed(() => {
  const info = props.state.chatAccounts?.accountInfoByName?.[account]
  const name = String(info?.nickname || info?.nickName || info?.nick_name || info?.selfDisplayName || '').trim()
  return name && name !== account && !name.startsWith('wxid_') ? name : ''
})

// Media URLs and sender fallbacks must use the source chat, even when another chat is selected.
const normalizer = createMessageNormalizer({
  apiBase: props.apiBase,
  getSelectedAccount: () => account,
  getSelectedContact: msg => sources.get(msg.username)
})
const shared = {
  ...props.state,
  highlightMessageId: '', highlightServerIdStr: '',
  // Editing and downloading rely on the active regular conversation.
  shouldShowImageLargeReload: () => false,
  shouldShowEmojiDownload: () => false,
  transcribeVoiceLocally: transcribe,
  openMediaContextMenu: event => event.preventDefault(),
  openImagePreview: (url, _, id) => openFlattenPreview(url, id),
  openVideoPreview: (url, _, id) => openFlattenPreview(url, id)
}

function openFlattenPreview(url, id) {
  const gallery = pages.value.flatMap(page => page.items.map(item => item.message))
    .sort((a, b) => a.createTime - b.createTime)
  props.state.openImagePreview(url, gallery, id)
}

function previewMedia(message) {
  if (message.renderType === 'video' && message.videoUrl) openFlattenPreview(message.videoUrl, message.id)
  else if (message.imageUrl) openFlattenPreview(message.imageUrl, message.id)
}
function setTranscript(id, text) {
  for (const page of pages.value) for (const { message } of page.items) {
    if (message.renderType === 'voice' && message.serverIdStr === id) {
      message.voiceTranscript = text
      message.voiceTranscriptStatus = 'success'
    }
  }
}
async function transcribe(message, { force = false } = {}) {
  if (message.voiceTranscriptStatus === 'loading') return
  message.voiceTranscriptStatus = 'loading'
  try {
    if (!message.serverIdStr || message.serverIdStr === '0') throw new Error('语音缺少消息编号')
    const result = await api.transcribeChatVoice({ account, server_id: message.serverIdStr, force })
    if (!result?.text) throw new Error('未识别到文字')
    setTranscript(message.serverIdStr, result.text)
  } catch (err) {
    message.voiceTranscriptStatus = 'error'
    message.voiceTranscriptError = err.message || '转写失败'
  }
}
async function restoreTranscripts(items) {
  const ids = items.filter(i => i.message.renderType === 'voice').map(i => i.message.serverIdStr).filter(Boolean)
  if (!ids.length) return
  try {
    const result = await api.lookupChatVoiceTranscriptionCache({ account, server_ids: ids })
    for (const id of ids) if (result.items?.[id]?.text) setTranscript(id, result.items[id].text)
  } catch { /* The audio itself is still playable without a cache. */ }
}

function makePage(rows) {
  let previous = 0
  return rows.map(row => {
    const contact = computed(() => sources.get(row.username))
    const message = reactive(normalizer(row))
    message.sourceName = computed(() => contact.value?.name || row.username)
    if (message.isSent) message.selfNickname = computed(() =>
      props.config.selfNickname || row.senderNickname || accountNickname.value || '我')
    message.showTimeDivider = !previous || row.createTime - previous >= 300
    message.timeDivider = formatTimeDivider(row.createTime)
    previous = row.createTime
    if (message.renderType === 'voice') message.id = 'flatten-' + message.id
    return {
      message,
      state: { ...shared, selectedContact: contact },
      get hit() { return { ...row, conversationName: message.sourceName, conversationAvatar: contact.value?.avatar } }
    }
  })
}

// Keep at most three batches mounted. Anchor the retained batch while moving either edge.
async function load(index, refresh = false) {
  if (busy.value || index < 0 || index >= cursors.length) return
  busy.value = true
  const { signal } = controller
  error.value = ''
  try {
    const result = await readFlattenPage(api, props.config, filters.value, cursors[index], signal)
    if (signal.aborted) return
    if (saved && !result.messages.length && index > 0) {
      saved = null
      cursors.length = 1
      busy.value = false
      return await load(0)
    }
    const page = { index, items: makePage(result.messages), nextCursor: result.nextCursor }
    const earlier = index < first.value
    const anchorIndex = earlier ? first.value : last.value
    const anchor = timeline.value.querySelector('[data-page="' + anchorIndex + '"]')
    const top = anchor?.getBoundingClientRect().top
    if (page.nextCursor) cursors[index + 1] = page.nextCursor
    if (refresh) pages.value = [...pages.value.slice(0, -1), page]
    else pages.value = earlier ? [page, ...pages.value.slice(0, 2)] : [...pages.value.slice(-2), page]
    await nextTick()
    if (signal.aborted) return
    void restoreTranscripts(page.items)
    if (timeline.value && anchor) timeline.value.scrollTop += anchor.getBoundingClientRect().top - top
    restorePosition()
  } catch (err) {
    if (signal.aborted) return
    failedIndex = index
    if (!refresh) error.value = err.message || '加载失败'
  } finally {
    if (!signal.aborted) busy.value = false
  }
}
function restorePosition() {
  const el = timeline.value
  if (!saved || !el?.clientHeight) return
  const target = Array.from(el.querySelectorAll('[data-msg-id]')).find(node => node.dataset.msgId === saved.id)
  if (target) {
    const desired = el.scrollTop + target.getBoundingClientRect().top - el.getBoundingClientRect().top - saved.offset
    el.scrollTop = desired
    if (desired > el.scrollTop + 1 && hasMore.value && pages.value.length === 1) {
      nextTick(() => load(last.value + 1))
      return
    }
  }
  saved = null
}
let saveTimer
function capturePosition() {
  const el = timeline.value
  if (!el?.clientHeight || saved) return
  const top = el.getBoundingClientRect().top
  for (const node of el.querySelectorAll('[data-msg-id]')) {
    const rect = node.getBoundingClientRect()
    if (rect.bottom <= top) continue
    const index = Number(node.closest('[data-page]').dataset.page)
    return {
      cursors: cursors.slice(0, index + 1), id: node.dataset.msgId, offset: rect.top - top
    }
  }
}
function rememberPosition() {
  clearTimeout(saveTimer)
  if (Object.keys(filters.value).length) return
  const position = capturePosition()
  if (position) emit('position', props.config, position)
}
function restart(query, position) {
  controller.abort()
  controller = new AbortController()
  busy.value = false
  filters.value = query
  pages.value = []
  saved = position
  cursors = position?.cursors.slice() || [null]
  timeline.value.scrollTop = 0
  load(cursors.length - 1)
}
function changeQuery(query) {
  rememberPosition()
  restart(query, Object.keys(query).length ? null : props.config.position)
}
function refresh() {
  restart(filters.value, capturePosition() || saved)
}
function scroll() {
  const el = timeline.value
  if (!el?.clientHeight || busy.value || error.value) return
  clearTimeout(saveTimer)
  saveTimer = setTimeout(rememberPosition, 180)
  if (el.scrollTop < 160 && first.value > 0) load(first.value - 1)
  else if (el.scrollHeight - el.clientHeight - el.scrollTop < 360 && hasMore.value) load(last.value + 1)
}
defineExpose({ rememberPosition, openSearch: () => toolbar.value?.openSearch(), closeTools: () => toolbar.value?.close() })
let refreshTimer
function queueTailRefresh() {
  if (!props.active || hasMore.value || refreshTimer) return
  refreshTimer = setTimeout(() => {
    refreshTimer = null
    if (busy.value) return queueTailRefresh()
    if (props.active && last.value >= 0 && !hasMore.value && !error.value) load(last.value, true)
  }, 1500)
}
watch(() => props.revision, queueTailRefresh)
function resume() {
  if (!pages.value.length) load(cursors.length - 1)
  else {
    restorePosition()
    queueTailRefresh()
  }
}
watch(() => props.active, active => {
  if (active) nextTick(resume)
  else rememberPosition()
})
onMounted(() => {
  window.addEventListener('pagehide', rememberPosition)
  if (props.active) resume()
})
onBeforeUnmount(() => {
  clearTimeout(refreshTimer)
  rememberPosition()
  window.removeEventListener('pagehide', rememberPosition)
  controller.abort()
})
</script>
