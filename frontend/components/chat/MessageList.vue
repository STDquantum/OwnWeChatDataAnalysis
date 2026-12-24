<template>
  <div ref="messageContainerRef" class="message-list flex-1 overflow-y-auto p-4 min-h-0"
    @scroll="onMessageScroll" @wheel.passive="onMessageWheel">
    <div v-if="selectedContact && hasOlderMessages" class="flex justify-center mb-4"
      :class="{ 'sticky top-0 z-10': loadingOlderMessages }" role="status">
      <button
        type="button" class="message-list-load-more text-xs px-3 py-1 select-none rounded-full"
        :class="loadingOlderMessages ? 'loading-history' : 'cursor-pointer hover:underline'"
        :disabled="loadingOlderMessages"
        @click="requestOlderMessages"
      >
        <template v-if="loadingOlderMessages">
          <i class="fa-solid fa-spinner fa-spin mr-1" aria-hidden="true"></i>正在加载更早的消息…
        </template>
        <template v-else-if="!searchContext.active && messagesMeta[selectedContact.username]?.emptyFilterPage">
          本次未找到匹配消息，上滑或点击继续查找
        </template>
        <template v-else>上滑或点击加载更多</template>
      </button>
    </div>

    <div v-if="isLoadingMessages && !hasOlderMessages && messages.length === 0" class="message-list-status text-center text-sm py-6">
      加载中...
    </div>
    <ErrorNotice v-else-if="messagesError" :message="messagesError" compact class="text-center text-sm text-red-500 py-6" />
    <div v-else-if="messages.length === 0 && !hasOlderMessages" class="message-list-status text-center text-sm py-6">
      暂无聊天记录
    </div>

    <MessageItem
      v-for="message in renderMessages"
      :key="message.id"
      :message="message"
      :state="state"
    />
  </div>
</template>

<script>
import { defineComponent } from 'vue'
import MessageItem from '~/components/chat/MessageItem.vue'

export default defineComponent({
  name: 'MessageList',
  components: { MessageItem },
  props: {
    state: { type: Object, required: true }
  },
  setup(props) {
    return {
      ...props.state
    }
  }
})
</script>

<style scoped>
.message-list-load-more.loading-history {
  background-color: var(--app-surface-bg);
  color: var(--app-text-primary);
  box-shadow: 0 1px 5px #0001;
}
</style>
