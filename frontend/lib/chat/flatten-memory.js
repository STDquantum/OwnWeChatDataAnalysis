import { computed, ref } from 'vue'

const legacyKey = account => 'chat:flatten:v1:' + encodeURIComponent(account)
const key = account => 'chat:flatten:v2:' + encodeURIComponent(account)
const positionKey = config => key(config.account) + ':position:' + config.id

function midnight(value, offset = 0) {
  if (!value) return null
  const date = new Date(value + 'T00:00:00')
  date.setDate(date.getDate() + offset)
  return date.getTime() / 1000
}

export function makeFlattenConfig(account, usernames, startDate, endDate, sessions) {
  return {
    account, usernames, startDate, endDate,
    start: midnight(startDate), end: midnight(endDate, 1),
    range: startDate || endDate ? [startDate || '最早', endDate || '现在'].join(' 至 ') : '全部时间',
    sources: new Map(usernames.map(id => [id, sessions.get(id) || { username: id, name: id }]))
  }
}

function hydrate(data, account, sessions) {
  if (!Array.isArray(data?.usernames) || !data.usernames.length ||
      !data.usernames.every(id => typeof id === 'string' && id) ||
      typeof data.id !== 'string' || !data.id) return null
  const config = makeFlattenConfig(account, data.usernames, data.startDate, data.endDate, sessions)
  if (![config.start, config.end].every(t => t === null || Number.isFinite(t))) return null
  config.id = data.id
  config.name = String(data.name || '').trim() || '展平聊天'
  try {
    const position = JSON.parse(localStorage.getItem(positionKey(config))) || data.position
    if (Array.isArray(position?.cursors) && position.cursors[0] === null &&
        position.cursors.slice(1).every(c => Array.isArray(c) && c.length === 4) &&
        typeof position.id === 'string' && Number.isFinite(position.offset)) config.position = position
  } catch { /* A broken bookmark should not hide the conversation. */ }
  return config
}

export function useFlattenCollection() {
  const items = ref([])
  const current = ref(null)
  const error = ref('')
  const version = ref(0)
  const active = computed(() => !!current.value)
  let account = ''

  // Store positions separately so scrolling never rewrites the other conversations.
  function persist() {
    if (!account) return
    try {
      const entries = items.value.map(({ id, name, usernames, startDate, endDate }) =>
        ({ id, name, usernames, startDate, endDate }))
      localStorage.setItem(key(account), JSON.stringify({ entries, activeId: current.value?.id || null }))
      error.value = ''
    } catch {
      error.value = '无法保存展平聊天，请检查本地存储空间'
    }
  }

  function restore(nextAccount, contacts, reopen) {
    if (!nextAccount || account === nextAccount) return
    reset()
    account = nextAccount
    try {
      const data = JSON.parse(localStorage.getItem(key(account)))
      const legacy = data ? null : JSON.parse(localStorage.getItem(legacyKey(account)))
      const entries = legacy ? [{ ...legacy, id: 'legacy', name: '展平聊天' }] : data?.entries || []
      const sessions = new Map(contacts.map(c => [c.username, c]))
      items.value = entries.map(entry => hydrate(entry, account, sessions)).filter(Boolean)
      const activeId = legacy?.active ? 'legacy' : data?.activeId
      if (reopen) current.value = items.value.find(item => item.id === activeId) || null
      if (legacy && items.value.length) {
        const config = items.value[0]
        if (config.position) localStorage.setItem(positionKey(config), JSON.stringify(config.position))
        persist()
        if (!error.value) localStorage.removeItem(legacyKey(account))
      }
    } catch {
      error.value = '无法读取已保存的展平聊天'
    }
  }

  function reset() {
    account = ''
    items.value = []
    current.value = null
    error.value = ''
  }

  function select(item) {
    if (current.value === item || (item && !items.value.includes(item))) return
    current.value = item
    persist()
  }

  function apply(config, editing) {
    if (config.account !== account) return
    if (editing) {
      const index = items.value.indexOf(editing)
      if (index < 0) return
      const ids = new Set(config.usernames)
      const sameFilters = editing.startDate === config.startDate && editing.endDate === config.endDate &&
        editing.usernames.length === ids.size && editing.usernames.every(id => ids.has(id))
      if (sameFilters) {
        editing.name = config.name
      } else {
        config.id = editing.id
        items.value[index] = config
        version.value++
        try { localStorage.removeItem(positionKey(config)) } catch {}
      }
      current.value = items.value[index]
    } else {
      config.id = crypto.randomUUID()
      items.value.unshift(config)
      current.value = items.value[0]
    }
    persist()
  }

  function remove(item) {
    const index = items.value.indexOf(item)
    if (index < 0) return
    items.value.splice(index, 1)
    if (current.value === item) current.value = items.value[0] || null
    persist()
    try { localStorage.removeItem(positionKey(item)) } catch {}
  }

  function remember(config, position) {
    // An old pane can unmount after another one has become active.
    if (!items.value.includes(config)) return
    config.position = position
    try {
      localStorage.setItem(positionKey(config), JSON.stringify(position))
    } catch {
      error.value = '无法保存阅读位置，请检查本地存储空间'
    }
  }
  return { items, current, active, error, version, restore, reset, select, apply, remove, remember }
}
