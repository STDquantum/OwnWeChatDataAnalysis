<template>
  <details class="mt-2 max-w-lg rounded-md bg-[#f7f7f7]" @toggle="open = $event.target.open">
    <summary class="flex cursor-pointer items-center gap-3 p-3 list-none">
      <img v-if="cover && !coverFailed" :src="cover" loading="lazy" alt=""
           class="h-14 w-14 shrink-0 rounded object-cover object-top" @error="coverFailed = true" />
      <div class="min-w-0 flex-1">
        <div class="line-clamp-2 break-words text-sm font-medium">{{ post.title || '无标题笔记' }}</div>
        <div class="mt-1 text-xs text-gray-500">
          微信笔记
          <span v-if="post.note.imageCount"> · {{ post.note.imageCount }} 张图片</span>
          <span v-if="post.note.videoCount"> · {{ post.note.videoCount }} 段视频</span>
        </div>
      </div>
      <span class="shrink-0 text-xs text-[#576b95]">{{ open ? '收起' : '展开' }}</span>
    </summary>
    <div v-if="open" class="space-y-3 border-t border-gray-200 bg-white p-3 text-sm leading-6">
      <p v-if="!post.note.items.length" class="text-gray-500">没有可显示的笔记内容</p>
      <template v-for="(item, index) in post.note.items" :key="index">
        <p v-if="item.kind === 'text'" class="whitespace-pre-wrap break-words"><template
          v-for="(seg, i) in parseTextWithEmoji(item.text)" :key="i"
        ><span v-if="seg.type === 'text'">{{ seg.content }}</span><img v-else :src="seg.emojiSrc"
          :alt="seg.content" class="inline-block h-5 w-5 align-text-bottom" /></template></p>
        <div v-else-if="!useCache || failed[index] || item.kind === 'file'"
             class="rounded bg-gray-100 p-2 text-center text-xs text-gray-500">
          {{ item.label }} · {{ item.kind === 'file' ? '附件' : useCache ? '本地未找到' : '已关闭本地缓存' }}
        </div>
        <button v-else type="button" class="relative mx-auto block max-w-full cursor-pointer"
                :aria-label="(preview[index] ? '查看缩略图 ' : '预览 ') + item.label"
                @click.stop="openMedia(index)">
          <img v-if="item.kind === 'image' || preview[index]" :src="source(index, !!preview[index])"
               :alt="item.label" loading="lazy" class="max-w-full rounded" @error="failed[index] = true" />
          <video v-else :src="source(index)" :poster="source(index, true)" preload="metadata" muted playsinline
                 class="w-full rounded" @error="preview[index] = true" />
          <span v-if="preview[index]" class="absolute bottom-2 left-2 rounded bg-black/65 px-2 py-1 text-xs text-white">
            {{ item.label }} · 仅缩略图
          </span>
          <span v-else-if="item.kind === 'video'" aria-hidden="true"
                class="absolute inset-0 flex items-center justify-center">
            <svg viewBox="0 0 24 24" class="h-12 w-12 rounded-full bg-black/50 p-2 text-white" fill="currentColor">
              <path d="M8 5v14l11-7z" />
            </svg>
          </span>
        </button>
      </template>
    </div>
  </details>
</template>

<script setup>
import { ref, watch } from 'vue'
import { parseTextWithEmoji } from '~/lib/wechat-emojis'

const emit = defineEmits(['preview'])
const props = defineProps({
  post: { type: Object, required: true },
  account: String,
  cover: String,
  useCache: Boolean,
})
const apiBase = useApiBase()
const open = ref(false)
const coverFailed = ref(false)
const failed = ref({})
const preview = ref({})
watch(open, expanded => {
  if (expanded) {
    failed.value = {}
    preview.value = {}
  }
})
const source = (index, thumbnail = false) => `${apiBase}/sns/note_media?${new URLSearchParams({
  account: props.account, post_id: props.post.id, index: String(index), thumbnail: thumbnail ? '1' : '0',
})}`

const openMedia = index => {
  const media = []
  let selected = -1
  props.post.note.items.forEach((item, i) => {
    if (failed.value[i] || !['image', 'video'].includes(item.kind)) return
    if (index === i) selected = media.length
    const video = item.kind === 'video'
    const thumbnailOnly = !!preview.value[i]
    media.push({
      type: video && !thumbnailOnly ? 6 : 2,
      noteSrc: source(i, thumbnailOnly),
      notePoster: video ? source(i, true) : '',
      thumbnailOnly,
      label: item.label,
    })
  })
  if (selected >= 0) emit('preview', media, selected)
}
</script>
