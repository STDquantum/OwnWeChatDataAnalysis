import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import vm from 'node:vm'
import { parse } from '@vue/compiler-sfc'

const source = readFileSync(new URL('../pages/index.vue', import.meta.url), 'utf8')
const script = parse(source).descriptor.scriptSetup.content.replace(/^import .*$/gm, '')
const settings = readFileSync(new URL('../lib/desktop-settings.js', import.meta.url), 'utf8')
  .replace(/^export /gm, '')

const runStartup = async ({ stored = null, accounts = ['ready-account'], accepted = true, fails = false, query = {} } = {}) => {
  let mounted
  let contextAvailable = true
  const paths = []
  const warnings = []
  const stages = []
  const router = { replace: async path => { paths.push(path) } }
  const getRouter = () => {
    if (!contextAvailable) throw new Error('Nuxt 上下文不可用')
    return router
  }
  vm.runInNewContext(`${settings}\n${script}`, {
    process: { client: true }, window: { wechatDesktop: { startupStage: stage => stages.push(stage) } },
    localStorage: { getItem: () => stored },
    ref: value => ({ value }),
    onMounted: callback => { mounted = callback },
    useRouter: getRouter,
    useRoute: () => ({ query }),
    navigateTo: path => getRouter().replace(path),
    isFirstUseAgreementAccepted: () => accepted,
    console: { warn: (...args) => warnings.push(args) },
    useChatAccountsStore: () => ({ accounts, error: fails ? '账号服务暂时不可用' : '', ensureLoaded: async () => {
      await Promise.resolve()
      // 模拟异步请求结束后，组合式函数不再能获取组件上下文。
      contextAvailable = false
    } }),
  })
  await mounted()
  return { paths, warnings, stages }
}

test('默认开启时，账号请求结束后仍能跳转到回看页', async () => {
  const result = await runStartup()
  assert.deepEqual(result.paths, ['/chat'])
  assert.deepEqual(result.stages, ['accounts'])
  assert.equal(result.warnings.length, 0)
})

test('手动关闭、没有账号或未同意协议时不自动跳转', async () => {
  for (const options of [{ stored: 'false' }, { accounts: [] }, { accepted: false }]) {
    assert.deepEqual((await runStartup(options)).paths, [])
  }
})

test('首页停留时主动结束启动进度，首次使用则等待协议页挂载', async () => {
  for (const options of [{ stored: 'false' }, { accounts: [] }, { fails: true }, { query: { guide: '1' } }]) {
    assert.equal((await runStartup(options)).stages.at(-1), 'ready')
  }
  assert.deepEqual((await runStartup({ accepted: false })).stages, [])
})

test('账号请求失败时留在首页并记录原因', async () => {
  const result = await runStartup({ fails: true })
  assert.deepEqual(result.paths, [])
  assert.equal(result.warnings.length, 1)
})

test('有数据且默认跳转开启时，主动进入引导页仍停留在引导页', async () => {
  const result = await runStartup({ query: { guide: '1' } })
  assert.deepEqual(result.paths, [])
  assert.equal(result.warnings.length, 0)
})
