<template>
  <section v-if="pins.length" class="pins shrink-0 border-b border-black/5" aria-label="群置顶消息">
    <div class="flex items-center">
      <button class="pin-row flex-1 min-w-0" @click="locate(pins[0])" title="定位到置顶消息">
        <svg class="shrink-0 text-[#07c160]" width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
          <path transform="rotate(40 12 12)" d="M6 3h12v2h-2v7l3 3v1h-6l-1 6-1-6H5v-1l3-3V5H6z"/>
        </svg>
        <span class="shrink-0 text-[#07b75b]">置顶</span>
        <span class="truncate" :class="{ 'privacy-blur': privacy }">{{ pins[0].preview }}</span>
      </button>
      <button v-if="pins.length > 1" class="pin-toggle shrink-0 px-4 py-2 text-xs opacity-70"
        :aria-expanded="expanded" @click="expanded = !expanded">
        {{ expanded ? '收起 ⌃' : pins.length + ' 条 ﹀' }}
      </button>
    </div>
    <div v-if="expanded" class="max-h-48 overflow-auto">
      <button v-for="pin in pins.slice(1)" :key="pin.id" class="pin-row w-full" @click="locate(pin)">
        <span class="truncate pl-6" :class="{ 'privacy-blur': privacy }">{{ pin.preview }}</span>
      </button>
    </div>
  </section>
</template>

<script setup>
import { ref, onMounted, onUnmounted, watch } from 'vue'
const props = defineProps({ account: String, username: String, revision: Number, privacy: Boolean })
const emit = defineEmits(['locate'])
const base = useApiBase()
const pins = ref([])
const expanded = ref(false)
let timer, request
async function refresh() {
  request?.abort()
  const controller = request = new AbortController()
  try {
    const result = await $fetch(base + '/chat/pins', {
      query: { account: props.account, username: props.username }, signal: controller.signal
    })
    if (!controller.signal.aborted) pins.value = result.pins || []
  } catch (error) {
    if (!controller.signal.aborted) console.warn('读取群置顶失败', error.message)
  }
}
function locate(pin) {
  expanded.value = false
  emit('locate', pin.id)
}
onMounted(refresh)
watch(() => props.revision, () => {
  if (!timer) timer = setTimeout(() => { timer = null; refresh() }, 1500)
})
onUnmounted(() => { clearTimeout(timer); request?.abort() })
</script>

<style scoped>
.pins { background: var(--app-surface-bg, #fafafa); color: var(--app-text-primary, #222); }
.pin-row { display: flex; align-items: center; gap: 8px; padding: 10px 18px; text-align: left; font-size: 13px; }
.pin-row:hover, .pin-toggle:hover { background: rgba(128,128,128,.1); }
</style>
