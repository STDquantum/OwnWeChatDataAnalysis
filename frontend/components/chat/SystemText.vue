<template>
  <template v-for="(seg, index) in segments" :key="index">
    <img v-if="seg.type === 'emoji'" :src="seg.emojiSrc" :alt="seg.content"
      class="inline-block w-[1.25em] h-[1.25em] align-text-bottom mx-px">
    <template v-else>{{ seg.content }}</template>
  </template>
</template>

<script setup>
import { computed } from 'vue'
import { parseTextWithEmoji } from '~/lib/wechat-emojis'

const props = defineProps({ text: String })
const segments = computed(() => parseTextWithEmoji(props.text))
</script>
