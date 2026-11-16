# WeChatDataAnalysis 本地版

面向微信 4.x 本地数据的查看与分析工具，使用 Nuxt/Vue 界面、FastAPI 后端和 Electron 桌面壳。

## 目录

- [支持范围](#支持范围)
- [Windows 源码运行](#windows-源码运行)
- [浏览器运行与前端开发](#浏览器运行与前端开发)
- [构建与测试](#构建与测试)
- [数据目录与隐私](#数据目录与隐私)
- [常见问题](#常见问题)
- [文档与致谢](#文档与致谢)

## 支持范围

| 功能 | 当前说明 |
| --- | --- |
| 聊天记录 | 查看、搜索及导出本机已有数据；支持范围取决于数据格式与媒体依赖。 |
| 朋友圈 | 读取本地数据和媒体；实际可用范围取决于数据库、密钥及本地文件。 |
| 实时更新 | 读取本机数据库及 WAL，更新工具自己的解密副本；微信未将新内容同步到本机时，工具无法获得这些新内容。 |
| 密钥获取 | 普通 Windows 流程使用 V4 内存扫描；手动 Hook 是单独的操作，见下文。已有有效密钥时可继续使用。 |
| 语音转文字 | 可选功能；需要单独安装后端依赖、下载模型，并确认模型许可。 |

## Windows 源码运行

以下命令在 **PowerShell** 中执行，当前目录为项目根目录。以下步骤使用 Windows、Python 3.11 和 Node.js 24。

### 1. 准备环境

- Python 3.11，项目的 Python 版本见 [`.python-version`](.python-version)。
- [uv](https://docs.astral.sh/uv/)：用于创建项目虚拟环境和安装锁定依赖。
- Node.js 24 与 npm：用于前端和 Electron。请确保两个命令都在终端中可用。
- 如需查看实际微信数据，还需要匹配的本地数据库和已知有效密钥；新消息实时更新还要求微信已将其写入本机数据库。

在项目根目录执行：

```powershell
python --version
uv --version
node --version
npm --version
```

首次获取源码后安装依赖：

```powershell
# 创建/同步 .venv；默认包含项目配置中的开发依赖
uv sync --locked

# 分别安装前端和桌面端的锁定依赖
npm --prefix frontend ci
npm --prefix desktop ci
```

`uv sync` 按锁文件同步 `.venv`，会移除不在所选依赖集合中的手动安装包。离线安装需要提前准备依赖缓存；`tools/key_wheels/` 用于查找 Windows `wx_key` wheel。

语音转文字是可选项，按需在同一个项目环境中同步：

```powershell
uv sync --locked --extra voice-transcription
```

安装后，在应用设置中下载并配置语音模型。

### 2. 生成前端

```powershell
npm --prefix frontend run generate
```

静态输出位于 `frontend/.output/public/`。源码、依赖或前端界面改动后，需要重新生成；运行中的桌面页面还需要重新打开才能加载新资源。

### 3. 启动桌面版

```powershell
.\启动桌面版.bat
```

该脚本使用项目内 `.venv` 和 `desktop/node_modules`，在本机启动 WCE_FREE 后端并打开 Electron，使用 `127.0.0.1:10499`。如果端口已被占用，脚本会停止启动；退出桌面后会尝试关闭启动的后端窗口及其子进程。

打开后，可在应用中检测或选择本地数据、使用已有密钥解密，然后查看聊天及其他记录。读取已有解密副本时不需要打开微信；要看到微信后续收到的新消息，需要微信先把数据同步到本机。

如果脚本提示缺少 Python、Electron 或静态界面，分别检查 `.venv/Scripts/python.exe`、`desktop/node_modules/electron/` 和 `frontend/.output/public/index.html`，然后重新执行对应安装或生成步骤。

### 密钥与手动 Hook

普通获取密钥与实时读取不会自动切换到 Hook。**“手动使用 Hook”必须由用户每次单独点击并确认**；此操作会关闭并重启电脑微信，然后对重启后的微信使用 Hook，可能要求重新登录或触发客户端安全提示。操作开始后，关闭页面不保证能中断它。仅在了解影响并保存未发送内容后使用。

V4 获取密钥会读取运行中的微信进程内存；因此它与单纯读取已有本地数据库不同。不要把密钥、解密后的数据库、聊天记录或日志提交到仓库。

## 浏览器运行与前端开发

### 使用已生成的静态前端

适合只需要浏览器界面，或需要手动启动后端进行排查的情况。先完成依赖安装和前端生成，然后在项目根目录的 PowerShell 中执行：

```powershell
$env:WCE_FREE_BACKEND = '1'
$env:WCE_FREE_DECRYPT = '1'
$env:WECHAT_TOOL_DATA_DIR = (Get-Location).Path
$env:WCE_FREE_OUTPUT_DIR = Join-Path (Get-Location).Path 'output\databases_wce_free'
$env:WECHAT_TOOL_PORT = '10399'
$env:PYTHONIOENCODING = 'utf-8'

.\.venv\Scripts\python.exe main.py
```

后端会在生成目录存在时挂载静态前端：

- 应用：<http://127.0.0.1:10399/>
- 健康检查：<http://127.0.0.1:10399/api/health>
- API 文档：<http://127.0.0.1:10399/docs>

按 `Ctrl+C` 停止后端。上面的环境变量只对当前 PowerShell 会话及其子进程有效；换终端后需要重新设置。不开启 WCE_FREE 开关时，程序可能走原生组件路径，不等同于本说明的运行模式。

### 前后端分开开发

1. 在第一个终端按上面的命令启动 WCE_FREE 后端，并保持运行。
2. 在第二个终端进入项目根目录，使用与后端相同的端口启动 Nuxt：

   ```powershell
   $env:WECHAT_TOOL_PORT = '10399'
   npm --prefix frontend run dev
   ```

3. 打开终端提示的前端地址，默认是 <http://localhost:3000>。Nuxt 将 `/api` 代理到配置的后端端口。

开发代理与后端静态页面可能是不同源；手动 Hook 的后端入口要求本机同源请求，因此需要从后端挂载的界面（例如 `http://127.0.0.1:10399/`）操作，不要依赖开发代理测试该入口。

## 构建与测试

### 前端静态构建

```powershell
npm --prefix frontend run generate
```

构建产物为 `frontend/.output/public/`，供上述后端或桌面源码运行使用。

### Python wheel

```powershell
uv build --wheel
```

构建的 Python wheel 输出在 `dist/`。

### 自动化测试

在项目根目录执行：

```powershell
# 后端：以合成数据验证实时刷新和包内依赖
.\.venv\Scripts\python.exe -m pytest -q tests/test_wce_free_refresh.py tests/test_wce_free_packaged_imports.py

# 前端：运行 package.json 中的测试脚本
npm --prefix frontend test
```

公开测试夹具请使用合成数据。

## 数据目录与隐私

| 路径 | 用途 |
| --- | --- |
| `src/`、`frontend/`、`desktop/` | 后端、界面和桌面源码。 |
| `output/` | 运行日志、密钥缓存、解密库、头像、导出和其他本机状态。 |
| `tmp/` | 临时处理或测试文件。 |
| `voice_models/` | 本机下载的语音模型。 |
| `.venv/`、`*/node_modules/`、`frontend/.output/` | 本机依赖与生成内容。 |

`output/` 和 `tmp/` 可能包含密钥或聊天数据，不要将这些内容提交到仓库。

## 常见问题

**实时状态可用，但没有新消息？** 检查微信是否已登录并把消息同步到本机、账号和数据库路径是否匹配，以及实时监听和 SSE 是否正常。

**左侧摘要和右侧消息不一致？** 先重新打开页面或使用手动刷新；再检查消息分片、数据库快照和后端错误。会话摘要按本地消息库计算。

**找不到原图或语音？** 媒体可能不在本机、缺少与账号匹配的图片密钥，或需要可选模型/解码组件。联网获取原图可能涉及第三方服务及费用，以界面说明和实际服务规则为准。

**端口被占用？** 桌面批处理使用 10499；先检查并关闭占用该端口的旧工具实例。若需更换端口，可修改批处理中的 `PORT` 设置。

## 文档与致谢

- [逆向调查与本地实现总报告](docs/WeChatDataAnalysis-逆向调查与本地实现总报告.md)：调查过程、WCE_FREE、实时更新、Hook 风险及验证边界。
- [原生组件接口调查](docs/project-native-interface-research.md) 和 [Windows 有效期调查](docs/windows-native-validity-investigation.md)：历史构建的研究记录。
- [第三方声明](docs/WeChatDataAnalysis-逆向调查与本地实现总报告.md#18-第三方声明)：部分依赖及素材说明。

本项目为非官方工具，与微信及其关联主体没有隶属、授权或合作关系。项目根目录目前没有项目许可证文件。
