<template>
  <video
    v-if="!ended && urls[index]"
    :key="urls[index]"
    :src="urls[index]"
    :style="transformStyle"
    class="pointer-events-none absolute inset-0 h-full w-full"
    :class="[preview ? 'object-contain' : 'object-cover', { invisible: !playing }]"
    autoplay muted playsinline
    @playing="playing = true"
    @error="playing = false; index++"
    @ended="ended = true"
  />
  <button
    v-if="preview"
    type="button"
    class="absolute left-3 top-3 z-10 rounded-full bg-black/65 px-3 py-1 text-sm text-white"
    @click.stop="restart"
  >
    {{ !urls[index] ? '实况视频不可用 · 重试' : ended ? '重播实况' : playing ? '实况播放中' : '正在加载实况' }}
  </button>
</template>

<script setup>
import { ref } from 'vue'

defineProps({
  urls: { type: Array, required: true },
  preview: Boolean,
  transformStyle: [Object, String]
})
const index = ref(0)
const ended = ref(false)
const playing = ref(false)
function restart() {
  if (!ended.value && playing.value) return
  index.value = 0
  playing.value = false
  ended.value = false
}
</script>
