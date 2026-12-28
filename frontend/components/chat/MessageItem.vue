<template>
  <div
    class="mb-4"
    :class="[
      (highlightMessageId === message.id || (highlightServerIdStr && message.serverIdStr && highlightServerIdStr === message.serverIdStr)) ? 'message-locate-highlight' : '',
      (highlightMessageId === message.id) ? 'bg-emerald-100/50 rounded-md px-2 py-1 -mx-2' : ''
    ]"
    :data-server-id="message.serverIdStr || ''"
    :data-msg-id="message.id"
    :data-create-time="message.createTime"
  >
    <div v-if="message.showTimeDivider" class="flex justify-center mb-3">
      <div class="message-time-divider px-2.5 py-0.5 text-xs">
        {{ message.timeDivider }}
      </div>
    </div>

    <div v-if="message.renderType === 'system'" class="flex justify-center">
      <div class="message-time-divider px-2.5 py-0.5 text-xs">
        <button v-if="message.sourceName" class="mr-1 hover:underline" :class="{ 'privacy-blur': privacyMode }"
          title="定位到原聊天" @click="$emit('locate')">{{ message.sourceName }} ↗</button>
        <template v-if="message.packetAnchor && !privacyMode && !message.sourceName && locatePacket && packetIndex >= 0">
          <img class="packet-symbol" src="/assets/images/wechat/wechat-trans-icon3.png" alt="">
          <span>{{ message.content.slice(0, packetIndex) }}</span><button type="button" class="packet-link"
            title="定位到原红包" @click.stop="locatePacket(message)">红包</button><span>{{ message.content.slice(packetIndex + 2) }}</span>
        </template>
        <template v-else-if="message.systemSegments?.length">
          <span
            v-for="(part, index) in message.systemSegments"
            :key="index"
            :class="{ 'system-member': part.username && !privacyMode }"
            :tabindex="part.username && !privacyMode ? 0 : undefined"
            @mouseenter="showMember($event, part)"
            @focus="showMember($event, part)"
            @mouseleave="memberTip = null"
            @blur="memberTip = null"
            @keydown.esc="memberTip = null"
          ><SystemText :text="part.text" /></span>
          <Teleport v-if="memberTip && !privacyMode" to="body">
            <div role="tooltip" class="system-member-tip" :style="memberTip.style">
              {{ memberTip.username }}{{ memberTip.matched ? '（群成员匹配）' : '' }}
            </div>
          </Teleport>
        </template>
        <SystemText v-else :text="message.content" />
      </div>
    </div>

    <div v-else class="flex items-center" :class="message.isSent ? 'justify-end' : 'justify-start'">
      <div class="flex items-start max-w-md" :class="message.isSent ? 'flex-row-reverse' : ''">
        <div
          class="relative"
          @mouseenter="onMessageAvatarMouseEnter(message)"
          @mouseleave="onMessageAvatarMouseLeave"
        >
          <div @click.stop="onMessageAvatarMouseEnter(message, true)" class="message-avatar h-[34px] w-[34px] flex-shrink-0 overflow-hidden rounded-md bg-gray-300" :class="[message.isSent ? 'ml-2.5' : 'mr-2.5', { 'privacy-blur': privacyMode }]">
            <div v-if="message.avatar" class="w-full h-full">
              <img
                v-chat-lazy-src="message.avatar"
                :alt="message.sender + '的头像'"
                class="w-full h-full object-cover"
                loading="lazy"
                decoding="async"
                fetchpriority="low"
                referrerpolicy="no-referrer"
                v-chat-media-perf="{ kind: 'message-avatar', meta: { conversation: selectedContact?.username || '', messageId: message.id, serverId: message.serverIdStr || '', senderUsername: message.senderUsername || '' } }"
                @error="onAvatarError($event, message)"
              >
            </div>
            <div
              v-else
              class="w-full h-full flex items-center justify-center text-white text-xs font-bold"
              :style="{ backgroundColor: message.avatarColor || (message.isSent ? '#4B5563' : '#6B7280') }"
            >
              {{ message.sender.charAt(0) }}
            </div>
          </div>

          <ContactProfileCard
            v-if="contactProfileCardOpen && contactProfileCardMessageId === String(message.id ?? '')"
            :state="state"
            class="absolute z-40 w-[400px] max-w-[92vw]"
            v-place-card="message.isSent"
          />
        </div>

        <div
          class="flex flex-col relative group"
          :class="[message.isSent ? 'items-end' : 'items-start', { 'privacy-blur': privacyMode }]"
          @contextmenu="openMediaContextMenu($event, message, 'message')"
        >
          <button v-if="message.sourceName" class="message-sender-name mb-1 max-w-full truncate text-xs hover:underline"
            title="定位到原聊天" @click="$emit('locate')">
            {{ message.sourceName }} ↗
            <span v-if="message.isSent"> · {{ message.selfNickname }}</span>
            <span v-else-if="message.isGroup && message.senderDisplayName"> · {{ message.senderDisplayName }}</span>
          </button>
          <div v-else-if="message.isGroup && !message.isSent && message.senderDisplayName" class="message-sender-name flex min-w-0 items-center gap-2 text-[11px] mb-1" :class="message.isSent ? 'text-right' : 'text-left'">
            <span class="truncate">{{ message.senderDisplayName }}</span>
            <span v-if="message.senderEnterpriseName" class="shrink-0 text-[#ff8000]">@{{ message.senderEnterpriseName }}</span>
          </div>
          <div
            class="absolute -top-6 z-10 rounded bg-black/70 text-white text-[10px] px-2 py-1 opacity-0 group-hover:opacity-100 transition-opacity pointer-events-none whitespace-nowrap"
            :class="message.isSent ? 'right-0' : 'left-0'"
          >
            {{ message.fullTime }}
          </div>

          <MessageContent :message="message" :state="state" />

          <ContactProfileCard
            v-if="isMentionContactProfileCardForMessage && isMentionContactProfileCardForMessage(message)"
            :state="state"
            class="absolute z-40 w-[400px] max-w-[92vw]"
            v-place-card="message.isSent"
          />
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import { computed, defineComponent, ref, toRef, unref } from 'vue'
import ContactProfileCard from '~/components/chat/ContactProfileCard.vue'
import MessageContent from '~/components/chat/MessageContent.vue'
import SystemText from '~/components/chat/SystemText.vue'

export default defineComponent({
  name: 'MessageItem',
  directives: {
    placeCard: {
      mounted(card, { value: sent }) {
        const anchor = card.parentElement
        const list = anchor.closest('.message-list')
        if (!list) return

        const place = () => {
          const bounds = list.getBoundingClientRect()
          const rect = anchor.getBoundingClientRect()
          const gap = 8
          const left = bounds.left + list.clientLeft + gap
          const top = bounds.top + list.clientTop + gap
          const right = left + list.clientWidth - 2 * gap
          const bottom = top + list.clientHeight - 2 * gap
          card.style.maxWidth = Math.max(0, right - left) + 'px'
          const width = card.offsetWidth
          const x = sent ? rect.right - width : rect.left
          card.style.left = Math.max(left, Math.min(x, right - width)) - rect.left + 'px'

          const above = rect.top - gap - top
          const below = bottom - rect.bottom - gap
          const height = bottom - top
          const flip = above > below && below < card.firstElementChild.scrollHeight + 2
          // A long message can span the whole viewport. Keep the card reachable.
          const available = Math.min(height, Math.max(160, flip ? above : below))
          card.style.setProperty('--card-body-height', Math.max(0, available - 2) + 'px')
          const y = flip ? rect.top - gap - card.offsetHeight : rect.bottom + gap
          card.style.top = Math.max(top, Math.min(y, bottom - card.offsetHeight)) - rect.top + 'px'
        }
        place()
        const observer = new ResizeObserver(place)
        for (const element of [list, anchor, card]) observer.observe(element)
        list.addEventListener('scroll', place, { passive: true })
        card.cleanupPlacement = () => {
          observer.disconnect()
          list.removeEventListener('scroll', place)
        }
      },
      beforeUnmount(card) {
        card.cleanupPlacement?.()
      }
    }
  },
  emits: ['locate'],
  components: { ContactProfileCard, MessageContent, SystemText },
  props: {
    state: { type: Object, required: true },
    message: { type: Object, required: true }
  },
  setup(props) {
    const memberTip = ref(null)
    const showMember = (event, part) => {
      if (!part.username || unref(props.state.privacyMode)) return
      const rect = event.currentTarget.getBoundingClientRect()
      const x = event.clientX || rect.left + rect.width / 2
      const y = event.clientY || rect.top
      const margin = Math.min(168, window.innerWidth / 2)
      memberTip.value = {
        username: part.username,
        matched: part.matched,
        style: {
          left: Math.max(margin, Math.min(x, window.innerWidth - margin)) + 'px',
          top: (y < 76 ? y + 22 : y - 14) + 'px',
          transform: y < 76 ? 'translateX(-50%)' : 'translate(-50%, -100%)'
        }
      }
    }
    return {
      memberTip,
      showMember,
      ...props.state,
      packetIndex: computed(() => props.message.content.indexOf('红包', props.message.content.indexOf('领取'))),
      message: toRef(props, 'message')
    }
  }
})
</script>

<style scoped>
.packet-symbol { display:inline-block; width:13px; margin-right:5px; vertical-align:-3px; }
.packet-link { color:#e58417; cursor:pointer; }
.packet-link:hover, .packet-link:focus-visible { text-decoration:underline; }
.system-member {
  cursor: help;
  text-decoration: underline dotted;
  text-underline-offset: 3px;
}
.system-member:hover, .system-member:focus {
  color: var(--app-text-primary);
}
.system-member-tip {
  position: fixed;
  z-index: 10000;
  pointer-events: none;
  width: max-content;
  max-width: min(320px, 95vw);
  overflow-wrap: anywhere;
  padding: 6px 10px;
  border-radius: 6px;
  background: #25272b;
  color: white;
  font: 13px/1.5 system-ui, sans-serif;
  box-shadow: 0 2px 8px #0003;
}

.chat-contact-card :deep(.contact-card-body) {
  max-height: min(680px, var(--card-body-height, calc(100vh - 120px)));
}

.chat-contact-card {
  background-color: #f8faf8;
  border: 1px solid #d4dad5;
  color: var(--app-text-primary);
  box-shadow: none;
}

html[data-theme='dark'] .chat-contact-card {
  background-color: #292d2a;
  border-color: #414842;
  box-shadow: none;
}

.chat-contact-card .bg-white {
  background-color: var(--app-surface-bg);
}

.chat-contact-card [class*='bg-[#F6F6F6]'] {
  background-color: var(--app-surface-soft);
}

.chat-contact-card .bg-gray-200 {
  background-color: var(--app-border-soft);
}

.chat-contact-card :is(.border-gray-100, .border-gray-200, .border-gray-300) {
  border-color: var(--app-border);
}

.chat-contact-card :is(.text-gray-900, .text-gray-800, .text-gray-700) {
  color: var(--app-text-primary);
}

.chat-contact-card :is(.text-gray-600, .text-gray-500, .text-gray-400) {
  color: var(--app-text-muted);
}
</style>
