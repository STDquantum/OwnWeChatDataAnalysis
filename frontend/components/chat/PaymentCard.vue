<script setup>
import { computed, ref } from 'vue'
import { getRedPacketText } from '~/lib/chat/formatters'

const props = defineProps({ message: { type: Object, required: true }, privacyMode: Boolean })
const dialog = ref(null)
const collection = computed(() => props.message.renderType === 'groupCollection')
const label = computed(() => collection.value ? '群收款' : '微信红包')
const title = computed(() => collection.value ? props.message.content : getRedPacketText(props.message))
const details = computed(() => props.message.paymentDetails || {})
const failed = ref(new Set())
const covers = computed(() => props.privacyMode || collection.value ? {} : props.message.redPacketCovers || {})
const available = (...urls) => urls.find(url => url && !failed.value.has(url))
const banner = computed(() => {
  const { sent, received } = covers.value
  return props.message.isSent ? available(sent, received) : available(received, sent)
})
const portrait = computed(() => available(covers.value.portrait, covers.value.detail))
const imageFailed = event => failed.value.add(event.target.getAttribute('src'))
const people = computed(() => details.value.people || [])
const interactive = computed(() => !props.privacyMode && (collection.value || Object.keys(details.value).length > 0))
const money = cents => '¥' + (cents / 100).toFixed(2)
const total = computed(() => people.value.reduce((sum, person) => sum + person.cents, 0))
const open = ref(false)
function showDetails() {
  if (!interactive.value || !dialog.value) return
  open.value = true
  dialog.value.showModal()
}
</script>

<template>
  <div class="wechat-special-card msg-radius" :class="[
    collection ? 'wechat-collection-card' : 'wechat-redpacket-card',
    { 'wechat-special-sent-side': message.isSent, 'wechat-redpacket-received': !collection && message.redPacketReceived, 'custom-packet': banner }
  ]">
    <template v-if="collection">
      <div class="wechat-collection-body">
        <span class="wechat-collection-icon" aria-hidden="true"></span>
        <div class="wechat-collection-title">
          {{ title }}
          <div v-if="message.collectionDetail" class="wechat-collection-detail">{{ message.collectionDetail }}</div>
        </div>
      </div>
      <div class="wechat-collection-label">群收款</div>
    </template>
    <template v-else>
      <img v-if="banner" :key="banner" class="packet-banner" :src="banner" alt="" loading="lazy" @error="imageFailed">
      <div class="wechat-redpacket-content">
        <img :src="message.redPacketReceived ? '/assets/images/wechat/wechat-trans-icon4.png' : '/assets/images/wechat/wechat-trans-icon3.png'" class="wechat-redpacket-icon" alt="">
        <div class="wechat-redpacket-info">
          <span class="wechat-redpacket-text">{{ title }}</span>
          <span v-if="message.redPacketReceived" class="wechat-redpacket-status">已领取</span>
        </div>
      </div>
      <div class="wechat-redpacket-bottom"><span>微信红包</span></div>
    </template>
    <button v-if="interactive" class="detail-trigger" type="button" aria-haspopup="dialog"
      :aria-label="'查看' + label + '详情'" @click.stop="showDetails">›</button>
    <Teleport v-if="interactive" to="body">
      <dialog ref="dialog" class="payment-dialog" :class="{ envelope: !collection, illustrated: portrait }" :aria-label="label + '详情'"
        @click.self.stop="dialog.close()" @keydown.stop @close="open = false">
        <section @click.stop>
          <header :class="{ 'full-cover': portrait && portrait === covers.portrait }">
            <button type="button" aria-label="关闭" autofocus @click="dialog.close()">×</button>
            <img v-if="open && portrait" :key="portrait" class="packet-portrait" :src="portrait"
              :alt="details.coverName || '红包封面'" @error="imageFailed">
            <div class="caption">
              <div v-if="!portrait">{{ label }}详情</div>
              <h2>{{ title }}</h2>
              <p v-if="message.senderDisplayName">{{ message.senderDisplayName }}{{ collection ? ' 发起' : ' 发出' }}</p>
            </div>
          </header>
          <div v-if="open" class="details">
            <template v-if="collection && people.length">
              <div class="line summary"><span>{{ people.length }} 人分摊</span><strong>合计 {{ money(total) }}</strong></div>
              <ul>
                <li v-for="(person, i) in people" :key="i" class="line">
                  <span>{{ person.displayName || person.username }}</span>
                  <strong>{{ money(person.cents) }}</strong>
                </li>
              </ul>
              <p>金额为发起时的分摊金额，付款状态未知。</p>
            </template>
            <p v-else-if="collection">这条消息没有可用的分摊名单和金额。</p>
            <template v-else>
              <div v-if="details.count" class="line"><span>发出个数</span><strong>{{ details.count }} 个</strong></div>
              <div v-if="people.length" class="line"><span>专属接收人</span><strong>{{ people[0].displayName || people[0].username }}</strong></div>
              <div v-if="details.coverName" class="line"><span>红包封面</span><strong>{{ details.coverName }}</strong></div>
            </template>
            <div v-if="details.expires" class="line expiry"><span>截止时间</span><time>{{ details.expires }}</time></div>
          </div>
        </section>
      </dialog>
    </Teleport>
  </div>
</template>

<style scoped>
.custom-packet { background: #e65340; }
.packet-banner { display:block; width:100%; aspect-ratio:720/264; object-fit:cover; border-radius:inherit; border-bottom-left-radius:0; border-bottom-right-radius:0; position:relative; z-index:1; }
.custom-packet .wechat-redpacket-content {
  position:absolute; inset:0 0 27px; z-index:1; align-items:flex-end; padding:0 10px 7px;
  background:linear-gradient(transparent 35%,rgba(0,0,0,.72)); border-radius:inherit;
}
.custom-packet .wechat-redpacket-icon { width:18px; height:21px; }
.custom-packet .wechat-redpacket-info { margin-left:6px; }
.custom-packet .detail-trigger { z-index:2; }
.custom-packet .wechat-redpacket-bottom::before { display:none; }
.payment-dialog.illustrated { width:min(92vw,clamp(270px,37vh,350px)); }
.payment-dialog.illustrated header { padding:0; background:#ef5541; }
.full-cover { display:grid; }
.full-cover .caption, .full-cover .packet-portrait { grid-area:1 / 1; }
.full-cover .caption { position:relative; align-self:end; min-width:0; }
.full-cover .packet-portrait { aspect-ratio:957/1584; object-fit:contain; }
.illustrated header button { z-index:1; border-radius:50%; background:#0005; }
.packet-portrait { display:block; width:100%; height:auto; }
.illustrated .caption { padding:10px 16px 16px; }
.illustrated h2 { margin-top:0; font-size:18px; }
.detail-trigger { position:absolute; inset:0; width:100%; display:flex; align-items:flex-end; justify-content:flex-end; padding:0 11px 5px; background:transparent; color:#ffffffb8; font:18px/18px sans-serif; border-radius:inherit; cursor:pointer; }
.detail-trigger:hover { background:#00000008; color:white; }
.payment-dialog { margin:auto; padding:0; border:0; border-radius:16px; width:min(360px,92vw); max-height:85vh; background:var(--app-surface-bg,#fff); color:var(--app-text-primary,#191919); box-shadow:0 16px 70px #0003; font-size:14px; overscroll-behavior:contain; }
.payment-dialog::backdrop { background:#0006; }
.payment-dialog.envelope { overflow:auto; scrollbar-width:none; }
.payment-dialog.envelope::-webkit-scrollbar { display:none; }
.envelope .details { padding-block:16px 14px; }
.envelope .line { padding-block:9px; }
header { position:relative; padding:18px 36px 22px; background:#109b50; color:white; text-align:center; overflow-wrap:anywhere; }
.envelope header { background:#c94c37; }
header button { position:absolute; top:10px; right:10px; width:32px; height:32px; cursor:pointer; font:24px/1 sans-serif; }
h2 { font-size:21px; font-weight:600; margin:9px 0 4px; }
header p { opacity:.85; font-size:13px; }
.details { padding:8px 20px 14px; }
.line { display:flex; align-items:baseline; justify-content:space-between; gap:15px; padding:12px 0; overflow-wrap:anywhere; font-variant-numeric:tabular-nums; }
.line strong { text-align:right; font-weight:500; }
li strong { flex:none; }
.summary, .expiry, .details p { color:var(--app-text-secondary,#777); font-size:13px; }
.summary strong { color:var(--app-text-primary,#191919); font-size:16px; }
.details p { padding:10px 0; }
ul { max-height:40vh; overflow:auto; }
li { border-top:1px solid #8882; }
</style>
