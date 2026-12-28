import { computed, ref } from 'vue'

export const isAbortError = (error, controller = null) => {
  return !!(
    controller?.signal?.aborted
    || error?.name === 'AbortError'
    || error?.cause?.name === 'AbortError'
    || error?.message === 'This operation was aborted'
  )
}

export function useContactProfile({ api, selectedAccount, selectedContact = ref(null) }) {
  const contactProfileCardOpen = ref(false)
  const contactProfileCardMessageId = ref('')
  const contactProfileLoading = ref(false)
  const contactProfileVerificationLoading = ref(false)
  const contactProfileVerificationLoaded = ref(false)
  const contactProfileVerificationError = ref('')
  const contactProfileError = ref('')
  const contactProfileData = ref(null)
  const CONTACT_PROFILE_REQUEST_TIMEOUT_MS = 4500
  const CONTACT_PROFILE_HOVER_INTENT_MS = 250
  const CONTACT_PROFILE_CACHE_TTL_MS = 5 * 60 * 1000
  const CONTACT_VERIFICATION_CACHE_TTL_MS = 5 * 60 * 1000
  const CONTACT_PROFILE_CACHE_MAX_ENTRIES = 128
  const contactProfileCache = new Map()
  const contactProfileInflight = new Map()
  const contactVerificationCache = new Map()
  const contactVerificationInflight = new Map()
  let contactProfileFetchSeq = 0
  let contactProfileHoverIntentTimer = null
  let contactProfileHoverHideTimer = null
  let activeContactProfileRequest = null
  let activeContactVerificationRequest = null

  const makeContactProfileCacheKey = (account, username) => (
    `${String(account || '').trim()}\u0000${String(username || '').trim()}`
  )

  const readTimedCache = (cache, key, ttlMs) => {
    const entry = cache.get(key)
    if (!entry) return null
    if ((Date.now() - Number(entry.updatedAt || 0)) > ttlMs) {
      cache.delete(key)
      return null
    }
    return entry
  }

  const writeTimedCache = (cache, key, data) => {
    cache.delete(key)
    cache.set(key, { updatedAt: Date.now(), data })
    while (cache.size > CONTACT_PROFILE_CACHE_MAX_ENTRIES) {
      const oldestKey = cache.keys().next().value
      if (oldestKey == null) break
      cache.delete(oldestKey)
    }
  }

  const withContactProfileTimeout = (promise, ms, message = '请求超时', controller = null) => {
    let timer = null
    return new Promise((resolve, reject) => {
      timer = setTimeout(() => {
        timer = null
        const error = new Error(message)
        error.code = 'ETIMEDOUT'
        if (controller && !controller.signal.aborted) {
          try { controller.abort() } catch {}
        }
        reject(error)
      }, Math.max(1, Number(ms || 0)))

      Promise.resolve(promise).then(
        (value) => {
          if (timer) clearTimeout(timer)
          timer = null
          resolve(value)
        },
        (error) => {
          if (timer) clearTimeout(timer)
          timer = null
          reject(error)
        }
      )
    })
  }

  const abortInflightRequest = (entry, inflight) => {
    if (!entry) return
    if (inflight.get(entry.key) === entry) inflight.delete(entry.key)
    if (entry.controller && !entry.controller.signal.aborted) {
      try { entry.controller.abort() } catch {}
    }
  }

  const abortActiveContactProfileRequest = () => {
    const entry = activeContactProfileRequest
    activeContactProfileRequest = null
    abortInflightRequest(entry, contactProfileInflight)
  }

  const abortActiveContactVerificationRequest = () => {
    const entry = activeContactVerificationRequest
    activeContactVerificationRequest = null
    abortInflightRequest(entry, contactVerificationInflight)
  }

  const abortContactRequestsExcept = (key) => {
    if (activeContactProfileRequest?.key && activeContactProfileRequest.key !== key) {
      abortActiveContactProfileRequest()
    }
    if (activeContactVerificationRequest?.key && activeContactVerificationRequest.key !== key) {
      abortActiveContactVerificationRequest()
    }
  }

  const requestContactProfile = ({ account, username }) => {
    const key = makeContactProfileCacheKey(account, username)
    const cached = readTimedCache(contactProfileCache, key, CONTACT_PROFILE_CACHE_TTL_MS)
    if (cached) return Promise.resolve(cached.data)

    const pending = contactProfileInflight.get(key)
    if (pending) {
      activeContactProfileRequest = pending
      return pending.promise
    }

    const controller = typeof AbortController === 'function' ? new AbortController() : null
    const params = {
      account,
      source: 'auto',
      username
    }
    if (controller) params.signal = controller.signal

    const entry = { key, controller, promise: null }
    entry.promise = withContactProfileTimeout(
      api.getChatContactProfile(params),
      CONTACT_PROFILE_REQUEST_TIMEOUT_MS,
      '联系人资料加载超时',
      controller
    ).then((response) => {
      writeTimedCache(contactProfileCache, key, response)
      return response
    }).finally(() => {
      if (contactProfileInflight.get(key) === entry) contactProfileInflight.delete(key)
      if (activeContactProfileRequest === entry) activeContactProfileRequest = null
    })
    contactProfileInflight.set(key, entry)
    activeContactProfileRequest = entry
    return entry.promise
  }

  const requestContactFriendVerifications = ({ account, username }) => {
    const key = makeContactProfileCacheKey(account, username)
    const cached = readTimedCache(contactVerificationCache, key, CONTACT_VERIFICATION_CACHE_TTL_MS)
    if (cached) return Promise.resolve(cached.data)

    const pending = contactVerificationInflight.get(key)
    if (pending) {
      activeContactVerificationRequest = pending
      return pending.promise
    }

    const controller = typeof AbortController === 'function' ? new AbortController() : null
    const params = {
      account,
      q: username,
      limit: 200,
      offset: 0
    }
    if (controller) params.signal = controller.signal

    const entry = { key, controller, promise: null }
    entry.promise = withContactProfileTimeout(
      api.listFriendVerifications(params),
      CONTACT_PROFILE_REQUEST_TIMEOUT_MS,
      '好友验证记录加载超时',
      controller
    ).then((response) => {
      const records = (Array.isArray(response?.items) ? response.items : [])
        .filter((item) => String(item?.userName || '').trim() === username)
        .map((item) => ({
          userName: username,
          isSender: !!item?.isSender,
          content: String(item?.content || '').trim(),
          remark: String(item?.remark || '').trim(),
          timeText: String(item?.timeText || '').trim(),
          timestamp: Number(item?.timestamp || 0)
        }))
      writeTimedCache(contactVerificationCache, key, records)
      return records
    }).finally(() => {
      if (contactVerificationInflight.get(key) === entry) contactVerificationInflight.delete(key)
      if (activeContactVerificationRequest === entry) activeContactVerificationRequest = null
    })
    contactVerificationInflight.set(key, entry)
    activeContactVerificationRequest = entry
    return entry.promise
  }

  const contactProfileInitialLoading = computed(() => (
    !!contactProfileLoading.value && !contactProfileData.value
  ))

  const contactProfileResolvedName = computed(() => {
    const profile = contactProfileData.value || {}
    const displayName = String(profile?.displayName || '').trim()
    if (displayName) return displayName
    const contactName = String(selectedContact.value?.name || '').trim()
    if (contactName) return contactName
    return String(profile?.username || selectedContact.value?.username || '').trim()
  })

  const contactProfileResolvedUsername = computed(() => {
    const profile = contactProfileData.value || {}
    return String(profile?.username || selectedContact.value?.username || '').trim()
  })

  const contactProfileResolvedNickname = computed(() => String(contactProfileData.value?.nickname || '').trim())
  const contactProfileResolvedAlias = computed(() => String(contactProfileData.value?.alias || '').trim())
  const contactProfileResolvedRegion = computed(() => String(contactProfileData.value?.region || '').trim())
  const contactProfileResolvedRemark = computed(() => String(contactProfileData.value?.remark || '').trim())
  const contactProfileResolvedSignature = computed(() => String(contactProfileData.value?.signature || '').trim())
  const contactProfileResolvedSource = computed(() => String(contactProfileData.value?.source || '').trim())
  const contactProfileResolvedGroupNickname = computed(() => String(contactProfileData.value?.groupNickname || '').trim())
  const contactProfileIsFriend = computed(() => String(contactProfileData.value?.type || '').trim() === 'friend')
  const contactProfileFriendVerifications = computed(() => (
    Array.isArray(contactProfileData.value?.friendVerifications)
      ? contactProfileData.value.friendVerifications
      : []
  ))
  const contactProfileResolvedHeaderSubtitle = computed(() => {
    const username = contactProfileResolvedUsername.value
    if (username) return `微信ID：${username}`
    const alias = contactProfileResolvedAlias.value
    return alias ? `微信号：${alias}` : ''
  })
  const contactProfileResolvedAddTime = computed(() => {
    const text = String(contactProfileData.value?.addTimeText || '').trim()
    if (text) return text
    const value = contactProfileData.value?.addTime
    if (value == null || value === '') return ''
    const ts = Number(value)
    if (!Number.isFinite(ts) || ts <= 0) return ''
    const date = new Date((ts > 10000000000 ? ts : ts * 1000))
    if (Number.isNaN(date.getTime())) return ''
    const y = date.getFullYear()
    const m = String(date.getMonth() + 1).padStart(2, '0')
    const d = String(date.getDate()).padStart(2, '0')
    return `${y}-${m}-${d}`
  })
  const contactProfileResolvedCommonChatroomCount = computed(() => {
    const value = contactProfileData.value?.commonChatroomCount
    if (value == null || value === '') return null
    const count = Number(value)
    return Number.isFinite(count) && count >= 0 ? count : null
  })
  const contactProfileResolvedCommonChatrooms = computed(() => {
    const rows = Array.isArray(contactProfileData.value?.commonChatrooms)
      ? contactProfileData.value.commonChatrooms
      : []
    const seen = new Set()
    return rows
      .map((row) => {
        const item = row && typeof row === 'object' ? row : {}
        const username = String(item.username || item.roomUsername || '').trim()
        if (!username || seen.has(username)) return null
        seen.add(username)
        return {
          username,
          displayName: String(item.displayName || item.name || item.nickname || '').trim() || '未命名群聊',
          avatar: String(item.avatar || item.avatarUrl || '').trim(),
          avatarColor: String(item.avatarColor || '').trim() || '#07c160'
        }
      })
      .filter(Boolean)
  })
  const contactProfileHasMoreInfo = computed(() => (
    (contactProfileResolvedCommonChatroomCount.value != null && contactProfileResolvedCommonChatroomCount.value > 0)
    || contactProfileResolvedCommonChatrooms.value.length > 0
    || !!contactProfileResolvedSource.value
    || !!contactProfileResolvedAddTime.value
  ))
  const contactProfileResolvedAvatar = computed(() => {
    const avatar = String(contactProfileData.value?.avatar || '').trim()
    if (avatar) return avatar
    return String(selectedContact.value?.avatar || '').trim()
  })
  const contactProfileResolvedAvatarColor = computed(() => (
    String(contactProfileData.value?.avatarColor || '').trim()
    || String(selectedContact.value?.avatarColor || '').trim()
    || '#6b7280'
  ))

  const contactProfileResolvedGender = computed(() => {
    const value = contactProfileData.value?.gender
    if (value == null || value === '') return ''
    const gender = Number(value)
    if (!Number.isFinite(gender)) return ''
    if (gender === 1) return '男'
    if (gender === 2) return '女'
    if (gender === 0) return '未知'
    return String(gender)
  })

  const contactProfileResolvedSourceScene = computed(() => {
    const value = contactProfileData.value?.sourceScene
    if (value == null || value === '') return null
    const scene = Number(value)
    return Number.isFinite(scene) ? scene : null
  })

  const applyCachedContactVerifications = (profile, account, username) => {
    const key = makeContactProfileCacheKey(account, username)
    const cached = readTimedCache(contactVerificationCache, key, CONTACT_VERIFICATION_CACHE_TTL_MS)
    contactProfileVerificationLoaded.value = !!cached
    contactProfileVerificationError.value = ''
    return {
      ...profile,
      friendVerifications: cached ? cached.data : []
    }
  }

  const loadContactFriendVerifications = async () => {
    const seq = contactProfileFetchSeq
    const account = String(selectedAccount.value || '').trim()
    const username = String(contactProfileData.value?.username || '').trim()
    if (!account || !username || !contactProfileIsFriend.value) return

    const key = makeContactProfileCacheKey(account, username)
    abortContactRequestsExcept(key)
    contactProfileVerificationLoading.value = true
    contactProfileVerificationError.value = ''
    try {
      const records = await requestContactFriendVerifications({ account, username })
      if (
        seq !== contactProfileFetchSeq
        || String(contactProfileData.value?.username || '').trim() !== username
      ) return
      contactProfileData.value = {
        ...(contactProfileData.value || {}),
        friendVerifications: records
      }
      contactProfileVerificationLoaded.value = true
    } catch (error) {
      if (seq !== contactProfileFetchSeq || isAbortError(error)) return
      contactProfileVerificationLoaded.value = false
      contactProfileVerificationError.value = error?.code === 'ETIMEDOUT'
        ? '加载超时，请重试'
        : (error?.message || '好友验证记录加载失败')
    } finally {
      if (seq === contactProfileFetchSeq) contactProfileVerificationLoading.value = false
    }
  }

  const fetchContactProfile = async (options = {}) => {
    const seq = ++contactProfileFetchSeq
    const username = String(options?.username || contactProfileData.value?.username || selectedContact.value?.username || '').trim()
    const displayNameFallback = String(options?.displayName || '').trim()
    const avatarFallback = String(options?.avatar || '').trim()
    const account = String(selectedAccount.value || '').trim()
    if (!username || !account) {
      contactProfileData.value = null
      contactProfileLoading.value = false
      return
    }
    const key = makeContactProfileCacheKey(account, username)
    abortContactRequestsExcept(key)

    const contextPatch = {
      groupNickname: String(options?.groupNickname || contactProfileData.value?.groupNickname || '').trim(),
      avatarColor: String(options?.avatarColor || contactProfileData.value?.avatarColor || selectedContact.value?.avatarColor || '').trim()
    }

    contactProfileLoading.value = true
    contactProfileError.value = ''
    try {
      const response = await requestContactProfile({ account, username })
      if (seq !== contactProfileFetchSeq) return
      const matched = response?.contact && typeof response.contact === 'object' ? response.contact : null
      if (matched) {
        const normalized = { ...matched, ...contextPatch, username }
        if (!String(normalized.displayName || '').trim() && displayNameFallback) {
          normalized.displayName = displayNameFallback
        }
        if (!String(normalized.avatar || '').trim() && avatarFallback) {
          normalized.avatar = avatarFallback
        }
        contactProfileData.value = applyCachedContactVerifications(normalized, account, username)
      } else {
        const fallbackType = username.endsWith('@chatroom')
          ? 'group'
          : (username.startsWith('gh_') ? 'official' : 'friend')
        contactProfileData.value = applyCachedContactVerifications({
          username,
          type: fallbackType,
          displayName: displayNameFallback || selectedContact.value?.name || username,
          avatar: avatarFallback || selectedContact.value?.avatar || '',
          avatarColor: contextPatch.avatarColor,
          nickname: '',
          alias: '',
          gender: null,
          region: '',
          remark: '',
          signature: '',
          source: '',
          sourceScene: null,
          addTime: null,
          addTimeText: '',
          commonChatroomCount: null,
          commonChatrooms: [],
          ...contextPatch
        }, account, username)
      }
    } catch (error) {
      if (seq !== contactProfileFetchSeq) return
      if (isAbortError(error)) return
      contactProfileData.value = applyCachedContactVerifications({
        username,
        type: username.endsWith('@chatroom') ? 'group' : (username.startsWith('gh_') ? 'official' : 'friend'),
        displayName: displayNameFallback || selectedContact.value?.name || username,
        avatar: avatarFallback || selectedContact.value?.avatar || '',
        avatarColor: contextPatch.avatarColor,
        nickname: '',
        alias: '',
        gender: null,
        region: '',
        remark: '',
        signature: '',
        source: '',
        sourceScene: null,
        addTime: null,
        addTimeText: '',
        commonChatroomCount: null,
        commonChatrooms: [],
        ...contextPatch
      }, account, username)
      contactProfileError.value = error?.code === 'ETIMEDOUT' ? '' : (error?.message || '加载联系人资料失败')
    } finally {
      if (seq === contactProfileFetchSeq) contactProfileLoading.value = false
    }
  }

  const clearContactProfileHoverIntentTimer = () => {
    if (contactProfileHoverIntentTimer) {
      clearTimeout(contactProfileHoverIntentTimer)
      contactProfileHoverIntentTimer = null
    }
  }

  const clearContactProfileHoverHideTimer = () => {
    if (contactProfileHoverHideTimer) {
      clearTimeout(contactProfileHoverHideTimer)
      contactProfileHoverHideTimer = null
    }
  }

  const closeContactProfileCard = () => {
    clearContactProfileHoverIntentTimer()
    clearContactProfileHoverHideTimer()
    contactProfileFetchSeq++
    abortActiveContactProfileRequest()
    abortActiveContactVerificationRequest()
    contactProfileLoading.value = false
    contactProfileVerificationLoading.value = false
    contactProfileVerificationLoaded.value = false
    contactProfileVerificationError.value = ''
    contactProfileCardOpen.value = false
    contactProfileCardMessageId.value = ''
  }

  const applyContactProfilePreview = (options = {}) => {
    const username = String(options?.username || '').trim()
    const account = String(selectedAccount.value || '').trim()
    if (!username || !account) return
    const displayName = String(options?.displayName || username).trim() || username
    const avatar = String(options?.avatar || '').trim()
    const avatarColor = String(options?.avatarColor || '').trim()
    const groupNickname = String(options?.groupNickname || '').trim()
    const currentUsername = String(contactProfileData.value?.username || '').trim()

    if (currentUsername !== username) {
      contactProfileData.value = applyCachedContactVerifications({
        username,
        type: username.endsWith('@chatroom') ? 'group' : (username.startsWith('gh_') ? 'official' : 'friend'),
        displayName,
        avatar,
        avatarColor,
        nickname: '',
        alias: '',
        gender: null,
        region: '',
        remark: '',
        signature: '',
        source: '',
        sourceScene: null,
        addTime: null,
        addTimeText: '',
        commonChatroomCount: null,
        commonChatrooms: [],
        groupNickname
      }, account, username)
      return
    }

    contactProfileData.value = applyCachedContactVerifications({
      ...(contactProfileData.value || {}),
      displayName: String(contactProfileData.value?.displayName || '').trim() || displayName,
      avatar: String(contactProfileData.value?.avatar || '').trim() || avatar,
      avatarColor: avatarColor || String(contactProfileData.value?.avatarColor || '').trim(),
      groupNickname
    }, account, username)
  }

  const openContactProfileCardAfterIntent = ({ cardId, ...options }) => {
    const username = String(options?.username || '').trim()
    const account = String(selectedAccount.value || '').trim()
    if (!cardId || !username || !account) return
    abortContactRequestsExcept(makeContactProfileCacheKey(account, username))
    applyContactProfilePreview({ ...options, username })
    contactProfileCardMessageId.value = cardId
    contactProfileCardOpen.value = true
    void fetchContactProfile({ ...options, username })
  }

  const scheduleContactProfileCard = (options = {}) => {
    clearContactProfileHoverIntentTimer()
    clearContactProfileHoverHideTimer()
    contactProfileHoverIntentTimer = setTimeout(() => {
      contactProfileHoverIntentTimer = null
      openContactProfileCardAfterIntent(options)
    }, CONTACT_PROFILE_HOVER_INTENT_MS)
  }

  const getMentionContactProfileCardId = (message, user) => {
    const messageId = String(message?.id ?? '').trim()
    const username = String(user?.username || '').trim()
    if (!messageId || !username) return ''
    return `mention:${messageId}:${username}`
  }

  const isMentionContactProfileCardForMessage = (message) => {
    const messageId = String(message?.id ?? '').trim()
    if (!messageId) return false
    return String(contactProfileCardMessageId.value || '').startsWith(`mention:${messageId}:`)
  }

  const onMessageAvatarMouseEnter = (message, immediate = false) => {
    if (!!message?.isSent) return
    const messageId = String(message?.id ?? '').trim()
    if (!messageId) return
    const username = String(message?.senderUsername || '').trim()
    if (!username || username === 'self') return

    const senderName = String(message?.senderDisplayName || message?.sender || '').trim()
    const senderAvatar = String(message?.avatar || '').trim()
    if (immediate) onContactCardMouseEnter()
    const open = immediate ? openContactProfileCardAfterIntent : scheduleContactProfileCard
    open({
      cardId: messageId,
      username,
      displayName: senderName,
      avatar: senderAvatar,
      avatarColor: String(message?.avatarColor || '').trim(),
      groupNickname: message?.isGroup ? senderName : ''
    })
  }

  const onMentionMouseEnter = (message, user) => {
    const username = String(user?.username || '').trim()
    if (!username) return
    if (username === 'notify@all') return
    const cardId = getMentionContactProfileCardId(message, user)
    if (!cardId) return

    const displayName = String(user?.displayName || user?.nickname || user?.remark || username).trim()
    const avatar = String(user?.avatar || '').trim()
    scheduleContactProfileCard({
      cardId,
      username,
      displayName,
      avatar,
      avatarColor: String(user?.avatarColor || '').trim(),
      groupNickname: displayName
    })
  }

  const onMessageAvatarMouseLeave = () => {
    clearContactProfileHoverIntentTimer()
    clearContactProfileHoverHideTimer()
    contactProfileHoverHideTimer = setTimeout(() => {
      closeContactProfileCard()
    }, 120)
  }

  const onMentionMouseLeave = () => {
    onMessageAvatarMouseLeave()
  }

  const onContactCardMouseEnter = () => {
    clearContactProfileHoverIntentTimer()
    clearContactProfileHoverHideTimer()
  }

  return {
    openContactProfileCardAfterIntent,
    contactProfileCardOpen,
    contactProfileCardMessageId,
    contactProfileLoading,
    contactProfileInitialLoading,
    contactProfileVerificationLoading,
    contactProfileVerificationLoaded,
    contactProfileVerificationError,
    contactProfileError,
    contactProfileData,
    contactProfileResolvedName,
    contactProfileResolvedUsername,
    contactProfileResolvedNickname,
    contactProfileResolvedAlias,
    contactProfileResolvedGender,
    contactProfileResolvedRegion,
    contactProfileResolvedRemark,
    contactProfileResolvedSignature,
    contactProfileResolvedSource,
    contactProfileResolvedGroupNickname,
    contactProfileIsFriend,
    contactProfileFriendVerifications,
    contactProfileResolvedSourceScene,
    contactProfileResolvedHeaderSubtitle,
    contactProfileResolvedAddTime,
    contactProfileResolvedCommonChatroomCount,
    contactProfileResolvedCommonChatrooms,
    contactProfileHasMoreInfo,
    contactProfileResolvedAvatar,
    contactProfileResolvedAvatarColor,
    fetchContactProfile,
    loadContactFriendVerifications,
    clearContactProfileHoverHideTimer,
    closeContactProfileCard,
    getMentionContactProfileCardId,
    isMentionContactProfileCardForMessage,
    onMessageAvatarMouseEnter,
    onMessageAvatarMouseLeave,
    onMentionMouseEnter,
    onMentionMouseLeave,
    onContactCardMouseEnter,
  }
}
