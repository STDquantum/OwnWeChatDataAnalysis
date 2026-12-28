import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { runInNewContext } from 'node:vm'
import { ref, computed } from 'vue'

test('background refresh preserves rows and the current selection while updating previews', async () => {
  const source = readFileSync(new URL('../composables/chat/useChatSessions.js', import.meta.url), 'utf8')
  const noop = () => {}
  const create = runInNewContext(source.replace(/^import .*$/gm, '').replace('export const', 'const') + '\nuseChatSessions', {
    window: {}, process: { client: true }, ref, computed, watch: noop, onMounted: noop,
    onUnmounted: noop, normalizeSessionPreview: s => s, createPerfTrace: () => ({ log: noop })
  })
  const sessions = ['a', 'b'].map(username => ({ id: username, username }))
  const api = { listChatSessions: async () => ({ sessions }) }
  const state = create({ selectedAccount: ref('one'), api })
  await state.loadSessionsForSelectedAccount()
  const original = state.contacts.value
  state.selectedContact.value = original[0]
  api.listChatSessions = async () => ({ sessions: [] })
  await state.refreshSessionsForSelectedAccount()
  assert.equal(state.contacts.value, original)
  api.listChatSessions = async () => { throw Error('offline') }
  await state.refreshSessionsForSelectedAccount()
  assert.equal(state.contacts.value, original)
  let finish
  api.listChatSessions = () => new Promise(resolve => { finish = resolve })
  const pending = state.refreshSessionsForSelectedAccount()
  state.selectedContact.value = original[1]
  assert.equal(state.contacts.value, original)
  finish({ sessions: [{ ...sessions[1], lastMessage: 'new' }, sessions[0]] })
  await pending
  assert.equal(state.contacts.value[1], original[0])
  assert.equal(state.selectedContact.value.username, 'b')
  assert.equal(state.selectedContact.value.lastMessage, 'new')
  assert.equal(state.contactsError.value, '')
})
