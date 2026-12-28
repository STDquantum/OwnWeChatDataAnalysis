import { selectSnsImageSource } from './sns-media-source.js'

export const normalizeMediaUrl = (apiBase, u) => {
  const raw = String(u || '').trim()
  if (!raw) return ''
  if (!/^https?:\/\//i.test(raw)) return raw
  try {
    const host = new URL(raw).hostname.toLowerCase()
    if (host.endsWith('.qpic.cn') || host.endsWith('.qlogo.cn')) {
      return `${apiBase}/chat/media/proxy_image?url=${encodeURIComponent(raw)}`
    }
  } catch {}
  return raw
}

// WeFlow replaces http->https for SNS CDN URLs; do the same before proxying/fetching.
export const upgradeTencentHttps = (u) => {
  const raw = String(u || '').trim()
  if (!raw) return ''
  if (!/^http:\/\//i.test(raw)) return raw
  try {
    const host = new URL(raw).hostname.toLowerCase()
    if (host.endsWith('.qpic.cn') || host.endsWith('.qlogo.cn') || host.endsWith('.tc.qq.com') || host.endsWith('.video.qq.com') || host === 'snsvideo.c2c.wechat.com') {
      return raw.replace(/^http:\/\//i, 'https://')
    }
  } catch {}
  return raw
}

const normalizeHex32 = (value) => {
  const raw = String(value ?? '').trim()
  if (!raw) return ''
  const hex = raw.replace(/[^0-9a-fA-F]/g, '').toLowerCase()
  return hex.length >= 32 ? hex.slice(0, 32) : ''
}

const mediaSizeKey = (m) => {
  const t = String(m?.type ?? '')
  const w = String(m?.size?.width || m?.size?.w || '').trim()
  const h = String(m?.size?.height || m?.size?.h || '').trim()
  const total = String(m?.size?.totalSize || m?.size?.total_size || m?.size?.total || '').trim()
  return `${t}:${w}:${h}:${total}`
}

const mediaSizeGroupIndex = (post, m, idx) => {
  const list = Array.isArray(post?.media) ? post.media : []
  const key = mediaSizeKey(m)
  const i0 = Number(idx) || 0
  if (!key || i0 <= 0) return i0
  let count = 0
  for (let i = 0; i < i0; i++) {
    if (mediaSizeKey(list[i]) === key) count++
  }
  return count
}

export const getSnsMediaUrl = ({ apiBase, account, useCache }, post, m, idx, rawUrl, options = {}) => {
  const preferFull = !!options?.preferFull
  const selectedSource = selectSnsImageSource(m, rawUrl, { preferFull })
  const raw = upgradeTencentHttps(String(selectedSource.url || '').trim())
  if (!raw) return ''
  const rawLower = raw.toLowerCase()

  // If backend already provides a local media endpoint, rewrite it to the effective API base
  // (so web builds with a custom API port still work).
  if (rawLower.startsWith('/api/')) return `${apiBase}${raw.slice(4)}`
  if (rawLower.startsWith('blob:') || rawLower.startsWith('data:')) return raw

  // For Moments images/thumbnails, prefer a backend endpoint that can decrypt local cache.
  if (/^https?:\/\//i.test(raw)) {
    try {
      const host = new URL(raw).hostname.toLowerCase()
      const isThumbRequest = selectedSource.kind === 'thumbnail'
      if (
        host.endsWith('.qpic.cn')
        || host.endsWith('.qlogo.cn')
        || host.endsWith('.tc.qq.com')
        // video.qq.com 同时承载视频与加密封面，这里只代理封面，避免把视频送进图片接口。
        || (host.endsWith('.video.qq.com') && isThumbRequest)
        || (host === 'snsvideo.c2c.wechat.com' && isThumbRequest)
      ) {
        const acc = String(account || '').trim()
        const ct = String(post?.createTime || '').trim()
        const w = String(m?.size?.width || m?.size?.w || '').trim()
        const h = String(m?.size?.height || m?.size?.h || '').trim()
        const ts = String(m?.size?.totalSize || m?.size?.total_size || m?.size?.total || '').trim()
        const sizeIdx = mediaSizeGroupIndex(post, m, idx)
        let md5 = normalizeHex32(m?.urlAttrs?.md5 || m?.thumbAttrs?.md5 || m?.urlAttrs?.MD5 || m?.thumbAttrs?.MD5)
        if (!md5) {
          const match = /[?&]md5=([0-9a-fA-F]{16,32})/.exec(raw)
          if (match?.[1]) md5 = normalizeHex32(match[1])
        }

        const parts = new URLSearchParams()
        if (acc) parts.set('account', acc)
        if (ct) parts.set('create_time', ct)
        if (w) parts.set('width', w)
        if (h) parts.set('height', h)
        if (/^\d+$/.test(ts)) parts.set('total_size', ts)
        parts.set('idx', String(Number(sizeIdx) || 0))

        const pid = String(post?.id || post?.tid || '').trim()
        if (pid) parts.set('post_id', pid)

        const mid = String(m?.id || '').trim()
        if (mid) parts.set('media_id', mid)

        const postType = String(post?.type || '1').trim()
        if (postType) parts.set('post_type', postType)

        const mediaType = String(m?.type || '2').trim()
        if (mediaType) parts.set('media_type', mediaType)

        const token = String(selectedSource.token || '').trim()
        if (token) parts.set('token', token)

        const key = String(selectedSource.key || '').trim()
        if (key) parts.set('key', key)

        parts.set('use_cache', useCache ? '1' : '0')
        // When cache is disabled, bust browser caching so backend really downloads+decrypts each time.
        if (!useCache) parts.set('_t', String(Date.now()))
        if (md5) parts.set('md5', md5)
        if (selectedSource.variant === 'full') parts.set('variant', 'full')
        // 修改后端媒体匹配逻辑时递增版本号，避免浏览器复用旧的错误缓存。
        parts.set('v', '16')
        parts.set('url', raw)
        return `${apiBase}/sns/media?${parts.toString()}`
      }
    } catch {}
  }

  return normalizeMediaUrl(apiBase, raw)
}

// Keep a few spare candidates so a failed thumbnail can be replaced without fetching more posts.
export function getContactMomentsPhotos(timeline, { apiBase, account, username }) {
  const urls = new Set()
  for (const post of timeline || []) {
    if (post.username !== username || !Array.isArray(post.media)) continue
    // Both classic photo posts (1) and newer galleries (54) contain photos.
    if (![1, 54].includes(Number(post.type))) continue
    for (const [index, media] of post.media.entries()) {
      if (!media || Number(media.type || 2) !== 2) continue
      const url = getSnsMediaUrl({ apiBase, account, useCache: true }, post, media, index)
      if (url) urls.add(url)
      if (urls.size === 8) return [...urls]
    }
  }
  return [...urls]
}
