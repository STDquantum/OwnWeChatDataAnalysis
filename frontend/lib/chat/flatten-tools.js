export function flattenParams(config, filters, cursor) {
  const { account, usernames, start, end } = config
  const from = filters.start == null ? start : Math.max(start ?? -Infinity, filters.start)
  if (end != null && from != null && from >= end) throw new Error('日期超出展平时间范围')
  return { account, usernames, ...filters, start: from, end, cursor }
}

// A filtered scan can have no matches in a batch while later batches contain results.
export async function readFlattenPage(api, config, filters, cursor, signal) {
  const messages = []
  let batches = 0
  do {
    signal.throwIfAborted()
    const params = flattenParams(config, filters, cursor)
    if (filters.keyword || filters.render_type) params.limit = 200
    const result = await api.flattenChat(params, signal)
    messages.push(...result.messages)
    cursor = result.nextCursor
    batches++
  } while (cursor && (!messages.length || (filters.keyword && messages.length < 15 && batches < 4)))
  return { messages, nextCursor: cursor }
}

function formatRow(row, config) {
  const source = config.sources.get(row.username)?.name || row.username
  const sender = row.isSent ? config.selfNickname || row.senderNickname || '我'
    : row.senderDisplayName || row.senderUsername || source
  const body = row.content || row.title || row.fileName || '[' + row.renderType + ']'
  const time = new Date(row.createTime * 1000).toLocaleString('zh-CN', { hour12: false })
  return time + '【' + source + '】' + sender + '\r\n' + body + '\r\n\r\n'
}

export async function runFlattenTask(api, config, filters, kind, signal, progress, transcript) {
  const voice = kind === 'voice'
  const chunks = ['\uFEFF']
  let cursor = null
  let count = 0
  let failed = 0
  if (voice) {
    const status = await api.getVoiceTranscriptionStatus()
    if (!status?.available) throw new Error(status?.reason || '请先在设置中准备本地语音模型')
  }
  do {
    const query = voice ? { ...filters, render_type: 'voice' } : filters
    const page = await readFlattenPage(api, config, query, cursor, signal)
    signal.throwIfAborted()
    cursor = page.nextCursor
    if (voice) {
      for (const row of page.messages) {
        signal.throwIfAborted()
        const id = row.serverIdStr
        if (!id || id === '0') { failed++; continue }
        try {
          const result = await api.transcribeChatVoice({ account: config.account, server_id: id })
          if (!result?.text) failed++
          else {
            transcript(id, result.text)
            count++
          }
        } catch { failed++ }
        progress('已转写 ' + count + ' 条，失败 ' + failed + ' 条')
      }
    } else {
      chunks.push(new Blob([page.messages.map(row => formatRow(row, config)).join('')]))
      count += page.messages.length
      progress('已整理 ' + count + ' 条')
    }
  } while (cursor)
  signal.throwIfAborted()
  if (voice) return progress('转写完成，成功 ' + count + ' 条，失败 ' + failed + ' 条')
  if (!count) return progress('没有可导出的消息')
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob(chunks, { type: 'text/plain;charset=utf-8' }))
  link.download = config.name.replace(/[\\/:*?"<>|]/g, '_') + '.txt'
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 60000)
  progress('已生成 ' + count + ' 条消息的 TXT 文件')
}
