<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { ImageOff, X } from '@lucide/vue'

const props = defineProps({
  preview: String, author: String, heading: String, description: String,
  sharedAt: String, isSent: Boolean
})
const logo = '/assets/images/wechat/channels-logo.svg'
const dialog = ref(null)
const visible = ref(false)
const failed = ref(false)
const hasCover = computed(() => props.preview && !failed.value)
const details = computed(() => [...new Set([props.heading, props.description]
  .map(value => value?.trim())
  .filter(value => value && !['视频号', '[视频号]'].includes(value) && !/当前.*版本.*不支持|请升级至最新版本/.test(value)))])
watch(() => props.preview, () => { failed.value = false })
async function openPreview() {
  visible.value = true
  await nextTick()
  dialog.value?.showModal()
}
</script>

<template>
  <button type="button" class="wechat-link-card-finder wechat-special-card msg-radius flex p-0"
    :class="{ 'wechat-special-sent-side': isSent }" aria-label="查看视频号封面和详情"
    aria-haspopup="dialog" @click.stop="openPreview">
    <span class="wechat-link-finder-cover" :class="{ 'wechat-link-finder-cover--empty': !hasCover }">
      <img v-if="hasCover" :src="preview" alt="视频号封面" class="wechat-link-finder-cover-img"
        referrerpolicy="no-referrer" loading="lazy" decoding="async" @error="failed = true">
      <span v-else class="wechat-link-finder-cover-placeholder"><ImageOff /></span>
      <span class="wechat-link-finder-cover-shade"></span>
      <span class="wechat-link-finder-meta">
        <span class="wechat-link-finder-author">
          <span class="wechat-link-finder-author-avatar"><img :src="logo" alt="" class="wechat-link-finder-author-avatar-img"></span>
          <span class="wechat-link-finder-author-name">{{ author || '视频号' }}</span>
        </span>
      </span>
    </span>
  </button>
  <Teleport v-if="visible" to="body">
    <dialog ref="dialog" aria-label="视频号详情" class="finder-dialog" @close="visible = false"
      @click.self="dialog.close()" @keydown.stop>
      <article>
        <button type="button" aria-label="关闭" class="close" @click="dialog.close()"><X :size="20" /></button>
        <img v-if="hasCover" class="cover" :src="preview" alt="视频号完整封面"
          referrerpolicy="no-referrer" @error="failed = true">
        <div v-else class="missing"><ImageOff :size="30" />{{ failed ? '封面加载失败' : '暂无封面' }}</div>
        <footer>
          <header><img :src="logo" alt="" width="23">{{ author || '视频号' }}</header>
          <div v-if="details.length" class="details">
            <p v-for="line in details" :key="line">{{ line }}</p>
          </div>
          <small v-if="sharedAt">分享于 {{ sharedAt }}</small>
          <p class="notice">视频号内容无法在此播放，请在微信中查看。</p>
        </footer>
      </article>
    </dialog>
  </Teleport>
</template>

<style scoped>
.finder-dialog {
  margin: auto; padding: 0; border: 0; border-radius: 14px;
  width: min(90vw, 780px); max-height: 92dvh; background: #111; color: white;
  box-shadow: 0 16px 64px #0006; overscroll-behavior: contain;
}
.finder-dialog::backdrop { background: rgb(0 0 0 / 75%); }
article { position: relative; }
.close {
  position: absolute; top: 12px; right: 12px; padding: 8px; cursor: pointer;
  border-radius: 50%; background: #0009; color: white;
}
.close:hover { background: #000d; }
.cover { display: block; object-fit: contain; width: 100%; height: 60dvh; }
.missing { display: flex; gap: 12px; align-items: center; justify-content: center; height: 30dvh; color: #aaa; }
footer { padding: 16px 22px; background: #202020; overflow-wrap: anywhere; font-size: 14px; }
header { display: flex; align-items: center; gap: 9px; font-weight: 600; font-size: 16px; }
.details { margin-top: 8px; white-space: pre-wrap; max-height: 12dvh; overflow: auto; }
small { display: block; margin-top: 6px; color: #aaa; font-size: 12px; }
.notice { margin-top: 12px; padding-top: 10px; border-top: 1px solid #ffffff20; color: #ccc; font-size: 13px; }
</style>
