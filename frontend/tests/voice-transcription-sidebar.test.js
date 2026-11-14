import { mount } from '@vue/test-utils'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { defineComponent, h, ref } from 'vue'
import { afterEach, describe, expect, it, vi } from 'vitest'

import VoiceTranscriptionSidebar from '~/components/chat/VoiceTranscriptionSidebar.vue'
import { useApi } from '~/composables/useApi'
import { clearProjectVoiceTranscripts, useChatMessages } from '~/composables/chat/useChatMessages'
import { notifyProjectVoiceTranscriptsInvalidated } from '~/lib/voice-transcript-invalidation'

vi.mock('~/lib/server-error-logging', () => ({ reportServerError: vi.fn() }))
vi.mock('~/stores/chatAccounts', () => ({
  useChatAccountsStore: () => ({ applySourceResponse: vi.fn() })
}))

const chatPageSource = readFileSync(resolve(process.cwd(), 'pages/chat/[[username]].vue'), 'utf8')
const voiceSidebarSource = readFileSync(resolve(process.cwd(), 'components/chat/VoiceTranscriptionSidebar.vue'), 'utf8')
const decryptPageSource = readFileSync(resolve(process.cwd(), 'pages/decrypt.vue'), 'utf8')
const useApiSource = readFileSync(resolve(process.cwd(), 'composables/useApi.js'), 'utf8')
const chatMessagesSource = readFileSync(resolve(process.cwd(), 'composables/chat/useChatMessages.js'), 'utf8')
const chatOverlaysSource = readFileSync(resolve(process.cwd(), 'components/chat/ChatOverlays.vue'), 'utf8')
const settingsDialogSource = readFileSync(resolve(process.cwd(), 'components/SettingsDialog.vue'), 'utf8')

const createDeferred = () => {
  let resolve
  let reject
  const promise = new Promise((resolvePromise, rejectPromise) => {
    resolve = resolvePromise
    reject = rejectPromise
  })

  return { promise, resolve, reject }
}

const mountChatMessagesState = (api) => {
  const selectedAccount = ref('account-a')
  const selectedContact = ref({ username: 'wxid_friend' })
  let state
  const wrapper = mount(defineComponent({
    setup() {
      state = useChatMessages({
        api,
        apiBase: 'http://127.0.0.1:10392/api',
        selectedAccount,
        selectedContact,
        realtimeEnabled: ref(false),
        privacyMode: ref(false),
        searchContext: ref({ active: false })
      })
      return () => h('div')
    }
  }))
  return { state, selectedAccount, selectedContact, wrapper }
}

const makeState = (overrides = {}) => ({
  voiceSidebarOpen: ref(true),
  voiceTranscriptionStatus: ref({
    available: true,
    model: 'medium',
    modelReady: true,
    requestedDevice: 'cuda',
    activeDevice: 'cuda',
    cuda: {
      available: true,
      devices: [{ name: 'NVIDIA GeForce RTX 3060 Laptop GPU' }]
    },
    models: [
      { id: 'small', name: 'Small', downloaded: true, size: '约 466 MB' },
      { id: 'medium', name: 'Medium', downloaded: true, size: '约 1.5 GB', selected: true }
    ]
  }),
  voiceTranscriptionStatusLoading: ref(false),

  voicePanelBusy: ref(false),
  voicePanelError: ref(''),
  voiceBatchConcurrency: ref(0),
  voiceBatchJob: ref({
    jobId: 'voice-batch-1',
    status: 'running',
    total: 10,
    completed: 4,
    success: 3,
    native: 2,
    cached: 1,
    failed: 1,
    percent: 40,
    requestedConcurrency: 0,
    concurrency: 3
  }),
  closeVoiceSidebar: vi.fn(),
  refreshVoicePanel: vi.fn(),
  setVoicePanelDevice: vi.fn(),
  setVoicePanelModel: vi.fn(),
  setVoiceBatchConcurrency: vi.fn(),
  openVoiceModelSettings: vi.fn(),
  startVoiceBatch: vi.fn(),
  cancelVoiceBatch: vi.fn(),
  ...overrides
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('聊天页语音转文字侧栏', () => {
  it('新后端限制并发与设备，缺少 GPU 组件时不能选择该模型', () => {
    const state = makeState({
      voiceBatchJob: ref({ status: 'idle', percent: 0 }),
      voiceTranscriptionStatus: ref({
        available: true, backend: 'zipformer', model: 'zipformer-small-ctc-int8',
        modelReady: true, requestedDevice: 'cpu', supportedDevices: ['cpu'],
        cuda: { available: true },
        models: [
          { id: 'zipformer-small-ctc-int8', name: 'Zipformer CTC', downloaded: true, runtimeAvailable: true },
          { id: 'qwen3-asr-06b-hf', name: 'Qwen GPU', downloaded: true, runtimeAvailable: false },
        ],
      }),
    })
    const wrapper = mount(VoiceTranscriptionSidebar, { props: { state } })
    expect(wrapper.get('.voice-concurrency-select').element.disabled).toBe(true)
    expect(wrapper.get('.voice-device-cuda').element.disabled).toBe(true)
    expect(wrapper.get('.voice-device-cpu').element.disabled).toBe(false)
    expect(wrapper.get('option[value="qwen3-asr-06b-hf"]').element.disabled).toBe(true)
    expect(wrapper.text()).toContain('缺少运行组件')
    expect(wrapper.text()).not.toContain('CUDA 失败自动回退 CPU')
  })

  it('快速切换多个账号时保留最后一次选择', () => {
    const accountChangeSource = chatPageSource.slice(
      chatPageSource.indexOf('const onAccountChange = async () =>'),
      chatPageSource.indexOf('const onGlobalClick = (event) =>')
    )

    expect(chatPageSource).toContain('let accountChangeQueued = false')
    expect(accountChangeSource).toMatch(
      /if \(accountChangeInProgress\) \{\s*accountChangeQueued = true\s*return\s*\}/s
    )
    expect(accountChangeSource).toContain('const accountAtStart = String(selectedAccount.value || \'\').trim()')
    expect(accountChangeSource).toMatch(
      /if \(accountAtStart !== String\(selectedAccount\.value \|\| ''\)\.trim\(\)\) \{[\s\S]*?accountChangeQueued = true[\s\S]*?return/s
    )
    expect(accountChangeSource).toMatch(
      /finally \{[\s\S]*?if \(accountChangeQueued[\s\S]*?\) \{[\s\S]*?accountChangeQueued = false[\s\S]*?void onAccountChange\(\)/s
    )
  })





  it('空闲时允许切换模型、设备并开始全部转写', async () => {
    const state = makeState({
      voiceBatchJob: ref({ status: 'idle', percent: 0 })
    })
    const wrapper = mount(VoiceTranscriptionSidebar, { props: { state } })

    await wrapper.get('.voice-model-select').setValue('small')
    expect(state.setVoicePanelModel).toHaveBeenCalledWith('small')

    await wrapper.get('.voice-device-cpu').trigger('click')
    expect(state.setVoicePanelDevice).toHaveBeenCalledWith('cpu')

    const concurrencyInput = wrapper.get('.voice-concurrency-select')
    expect(concurrencyInput.element.value).toBe('0')
    expect(concurrencyInput.attributes()).toMatchObject({ type: 'number', min: '0', step: '1', inputmode: 'numeric' })
    expect(concurrencyInput.attributes()).not.toHaveProperty('max')
    expect(wrapper.text()).toContain('并发线程数')
    expect(wrapper.text()).toContain('0 自动，输入正整数')
    for (const concurrency of [5, 16, 128]) {
      await concurrencyInput.setValue(String(concurrency))
      await concurrencyInput.trigger(concurrency === 128 ? 'keydown' : 'blur', concurrency === 128 ? { key: 'Enter' } : undefined)
      expect(state.setVoiceBatchConcurrency).toHaveBeenLastCalledWith(concurrency)
    }

    await wrapper.get('.voice-batch-start').trigger('click')
    expect(state.startVoiceBatch).toHaveBeenCalledTimes(1)
  })



  it('并发线程数保留非法草稿并在修正前阻止启动', async () => {
    const state = makeState({
      voiceBatchConcurrency: ref(2),
      voiceBatchJob: ref({ status: 'idle', percent: 0 })
    })
    const wrapper = mount(VoiceTranscriptionSidebar, { props: { state } })
    const input = wrapper.get('.voice-concurrency-select')

    for (const value of ['2.5', '-1']) {
      await input.setValue(value)
      await input.trigger('blur')
      expect(input.element.value).toBe(value)
      expect(input.attributes('aria-invalid')).toBe('true')
      expect(wrapper.text()).toContain('不支持：请输入 0 或正整数')
    }
    expect(state.setVoiceBatchConcurrency).not.toHaveBeenCalled()

    await wrapper.get('.voice-batch-start').trigger('click')
    expect(state.startVoiceBatch).not.toHaveBeenCalled()
    expect(state.setVoiceBatchConcurrency).not.toHaveBeenCalled()

    await input.setValue('128')
    expect(input.attributes('aria-invalid')).toBe('false')
    await wrapper.get('.voice-batch-start').trigger('click')
    expect(state.setVoiceBatchConcurrency).toHaveBeenLastCalledWith(128)
    expect(state.startVoiceBatch).toHaveBeenCalledTimes(1)
    expect(input.attributes('aria-invalid')).toBe('false')
  })

  it('空输入提交为自动，原生 badInput 不会被当成自动', async () => {
    const state = makeState({
      voiceBatchConcurrency: ref(3),
      voiceBatchJob: ref({ status: 'idle', percent: 0 })
    })
    const wrapper = mount(VoiceTranscriptionSidebar, { props: { state } })
    const input = wrapper.get('.voice-concurrency-select')

    await input.setValue('')
    await input.trigger('blur')
    expect(input.element.value).toBe('0')
    expect(state.setVoiceBatchConcurrency).toHaveBeenLastCalledWith(0)

    state.setVoiceBatchConcurrency.mockClear()
    wrapper.vm.onConcurrencyInput({ target: { value: '', validity: { badInput: true } } })
    await wrapper.get('.voice-batch-start').trigger('click')
    expect(state.setVoiceBatchConcurrency).not.toHaveBeenCalled()
    expect(state.startVoiceBatch).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('不支持：请输入 0 或正整数')
  })

  it('任务返回的 requestedConcurrency 会同步输入草稿', async () => {
    const state = makeState({
      voiceBatchConcurrency: ref(1),
      voiceBatchJob: ref({ status: 'idle', percent: 0 })
    })
    const wrapper = mount(VoiceTranscriptionSidebar, { props: { state } })
    const input = wrapper.get('.voice-concurrency-select')

    await input.setValue('2.5')
    await input.trigger('blur')
    state.voiceBatchJob.value = { jobId: 'voice-batch-2', status: 'running', requestedConcurrency: 128, concurrency: 128 }
    await wrapper.vm.$nextTick()

    expect(input.element.value).toBe('128')
    expect(input.attributes('aria-invalid')).toBe('false')
    expect(input.attributes()).toHaveProperty('disabled')
  })

  it('未下载模型不可直接选择，并提供设置下载入口', async () => {
    const state = makeState({
      voiceBatchJob: ref({ status: 'idle', percent: 0 }),
      voiceTranscriptionStatus: ref({
        available: false,
        model: 'large-v3',
        modelReady: false,
        modelSettingSource: 'settings',
        requestedDevice: 'cpu',
        cuda: { available: false, devices: [], reason: '未检测到 GPU' },
        reason: 'Whisper 模型尚未下载到本机缓存。',
        models: [
          { id: 'small', name: 'Small', downloaded: true },
          { id: 'large-v3', name: 'Large v3', downloaded: false, selected: true }
        ]
      })
    })
    const wrapper = mount(VoiceTranscriptionSidebar, { props: { state } })

    const options = wrapper.findAll('.voice-model-select option')
    expect(options.find((option) => option.attributes('value') === 'large-v3')?.attributes()).toHaveProperty('disabled')

    await wrapper.get('.voice-model-settings').trigger('click')
    expect(state.openVoiceModelSettings).toHaveBeenCalledTimes(1)
  })

  it('环境变量锁定推理设备时不可切换', () => {
    const state = makeState({
      voiceBatchJob: ref({ status: 'idle', percent: 0 }),
      voiceTranscriptionStatus: ref({
        available: true,
        model: 'medium',
        modelReady: true,
        modelSettingSource: 'settings',
        deviceSource: 'env',
        requestedDevice: 'cuda',
        activeDevice: 'cuda',
        cuda: { available: true, devices: [{ name: 'NVIDIA GPU' }] },
        models: [{ id: 'medium', name: 'Medium', downloaded: true, selected: true }]
      })
    })
    const wrapper = mount(VoiceTranscriptionSidebar, { props: { state } })

    expect(wrapper.get('.voice-device-cpu').attributes()).toHaveProperty('disabled')
    expect(wrapper.get('.voice-device-cuda').attributes()).toHaveProperty('disabled')
    expect(wrapper.text()).toContain('推理设备由启动环境变量固定')
  })

  it('聊天页对账号异步响应、失效任务及右侧面板互斥有保护', () => {
    expect(chatPageSource).toContain('voicePanelRequestRevision')
    expect(chatPageSource).toContain('voicePanelContextStillCurrent')
    expect(chatPageSource).toContain('isVoiceJobMissingError')
    expect(chatPageSource).toContain("searchState.closeMessageSearch('voice-panel')")
    expect(chatPageSource).toContain('toggleMessageSearch: toggleChatMessageSearch')
    expect(chatPageSource).toContain('toggleTimeSidebar: toggleChatTimeSidebar')
  })















  it('全局删除 API 不携带账号并调用明确的 all 路由', async () => {
    const fetch = vi.fn(async () => ({ accountsScanned: 2, accountsChanged: 1, deletedMessages: 3 }))
    vi.stubGlobal('useApiBase', () => 'http://127.0.0.1:10392/api')
    vi.stubGlobal('$fetch', fetch)
    const api = useApi()

    await api.deleteAllVoiceTranscriptionCache()
    expect(fetch).toHaveBeenCalledWith(
      '/chat/media/voice/transcription/cache/all',
      expect.objectContaining({ method: 'DELETE' })
    )
    expect(fetch).toHaveBeenCalledTimes(1)
  })

  it('窄窗口使用覆盖式抽屉而不是继续压缩聊天区', () => {
    expect(voiceSidebarSource).toContain('@media (max-width: 1100px)')
    expect(voiceSidebarSource).toMatch(/position:\s*absolute/)
    expect(voiceSidebarSource).toMatch(/width:\s*344px/)
    expect(voiceSidebarSource).toMatch(/width:\s*min\(344px, 100%\)/)
    expect(voiceSidebarSource).not.toContain('@media (max-width: 520px)')
  })

  it('使用紧凑的扁平分区和项目主题色', () => {
    expect(voiceSidebarSource).toContain('space-y-0 overflow-y-auto px-4 py-1')
    expect(voiceSidebarSource).toMatch(/\.voice-panel-section\s*\{[^}]*border-radius:\s*0;[^}]*padding:\s*12px 0;/s)
    expect(voiceSidebarSource).toMatch(/\.voice-panel-muted\s*\{[^}]*font-size:\s*11px;[^}]*line-height:\s*1\.45;/s)
    expect(voiceSidebarSource).toContain('var(--app-accent)')
    expect(voiceSidebarSource).not.toMatch(/#03c160|#245fbd/)
  })
})
