<template>
  <Teleport to="body">
    <div v-if="open" class="feature-overlay" @click.self="$emit('close')" @keydown.esc="$emit('close')">
      <section class="feature-dialog" role="dialog" aria-modal="true" aria-labelledby="feature-title">
        <h2 id="feature-title">功能暂不可用</h2>
        <p>当前本地版本尚未提供此功能。</p>
        <button type="button" @click="$emit('close')">知道了</button>
      </section>
    </div>
  </Teleport>
</template>
<script setup>
defineProps({ open: { type: Boolean, default: false } })
defineEmits(['close'])
</script>
<style scoped>
.feature-overlay { position: fixed; inset: 0; z-index: 9999; display: flex; align-items: center; justify-content: center; padding: 20px; background: rgba(0,0,0,.4); }
.feature-dialog { width: min(360px, 100%); padding: 24px; border-radius: 12px; background: var(--app-surface-bg, white); color: var(--app-text-primary, #222); box-shadow: 0 12px 36px rgba(0,0,0,.18); }
.feature-dialog h2 { font-size: 17px; font-weight: 600; }
.feature-dialog p { margin: 14px 0 22px; font-size: 14px; }
.feature-dialog button { display: block; margin-left: auto; padding: 7px 18px; border: 0; border-radius: 6px; background: #07b75b; color: white; cursor: pointer; }
</style>
