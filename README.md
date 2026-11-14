# WeChatDataAnalysis 本地版

面向微信 4.x 本地数据的查看与分析工具。当前副本使用 Nuxt/Vue 界面、FastAPI 后端和 Electron 桌面壳；Windows 源码运行时可选择 WCE_FREE 本地数据库实现，用于查看聊天、朋友圈和导出已有记录。

> 本版本仍处于验证阶段。功能、微信版本、平台和数据类型的兼容性并非全部完成验证。请仅处理自己有权访问的数据，并在操作前备份重要文件。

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
| AI 助手及部分写入操作 | 当前本地版本暂未提供，不应将界面占位视为已经实现。 |

WCE_FREE 主要替代部分数据库访问、解密、实时同步及导出封装路径；这不代表所有原版功能、原生组件和安全签名均已等价替换。`WES2-CLEANROOM` 是本地摘要封装，不能作为原厂数字签名或发布者身份认证。

## Windows 源码运行

以下命令在 **PowerShell** 中执行；除明确写出的 `Set-Location` 外，均假设当前目录是项目根目录。当前这份源码副本在 Windows 上使用 Python 3.11 和 Node.js 24 完成过构建与部分测试；其他版本及 macOS/Linux 需另行验证。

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

`uv sync` 会按锁文件同步 `.venv`，可能移除手动安装但不在所选依赖集合中的包；已有可用环境请先确认，不要在不希望改变的环境中直接执行。离线安装需要事先准备好所有依赖缓存；项目的 `tools/key_wheels/` 是 Windows `wx_key` wheel 的本地查找目录，但不能代替其他依赖的完整来源。

语音转文字是可选项，按需在同一个项目环境中同步：

```powershell
uv sync --locked --extra voice-transcription
```

安装依赖不等于已下载语音模型；模型需在应用设置中另行配置。GPU 支持和模型可用性需要按机器单独验证。

### 2. 生成前端

```powershell
npm --prefix frontend run generate
```

静态输出位于 `frontend/.output/public/`。源码、依赖或前端界面改动后，需要重新生成；运行中的桌面页面还需要重新打开才能加载新资源。

### 3. 启动桌面版

```powershell
.\启动桌面版.bat
```

该脚本使用项目内 `.venv` 和 `desktop/node_modules`，在本机启动 WCE_FREE 后端并打开 Electron；默认使用 `127.0.0.1:10399`。退出桌面后脚本会尝试结束该端口对应的后端进程，**运行前请确认 10399 没有被其他程序占用**。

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

桌面目录的 `npm run dev` 和 `npm run dev:static` 属于上游开发脚本，其原生运行时准备与外部后端假设不同于上述 WCE_FREE 启动脚本；在没有单独验证之前，不建议将它们当作本版本的首选启动方式。

## 构建与测试

### 前端静态构建

```powershell
npm --prefix frontend run generate
```

构建产物为 `frontend/.output/public/`，供上述后端或桌面源码运行使用；这一步**不生成 Windows 安装包**。

### Python wheel

```powershell
uv build --wheel
```

构建的 wheel 输出在 `dist/`。本版本曾以隔离构建确认 WCE_FREE 加解密与消息解析模块会包含在 wheel 内；wheel 本身不包含完整 Electron 桌面发行环境，也不保证所有可选模型与媒体组件可用。

### Windows 桌面安装包

`desktop/package.json` 保留了上游的 `dist:win` / `dist` 脚本，但它们仍包含原生 client/broker、清单、原生 ASR 和私有签名等构建检查。**当前尚未完成不依赖这套材料的 WCE_FREE 桌面发行包构建与验收**，所以不能保证运行上游打包命令就能得到可分发的本地版。

发布安装包前，应先改造并审查后端打包、静态资源、签名与更新流程，在干净 Windows 环境验证安装、启动、卸载和数据隔离。macOS 的构建脚本也有独立原生和签名要求，当前 WCE_FREE 交付范围未对其完成验证。

### 自动化测试

在项目根目录执行：

```powershell
# 后端：以合成数据验证实时刷新和包内依赖
.\.venv\Scripts\python.exe -m pytest -q tests/test_wce_free_refresh.py tests/test_wce_free_packaged_imports.py

# 前端：运行 package.json 中的测试脚本
npm --prefix frontend test
```

测试不会替代对真实微信版本、在线实时更新和媒体格式的独立验收。不要把真实账号、密钥或聊天数据作为公开测试夹具；手动 Hook 的真实执行也不属于以上自动测试。

## 数据目录与隐私

| 路径 | 用途 | 发布建议 |
| --- | --- | --- |
| `src/`、`frontend/`、`desktop/` | 后端、界面和桌面源码。 | 提交前仍需审查代码、资源与许可证。 |
| `output/` | 运行日志、密钥缓存、解密库、头像、导出和其他本机状态。 | **不要提交或打包**；其中可能包含完整个人数据。 |
| `tmp/` | 临时处理或测试文件。 | 不提交；其中也可能包含真实数据副本。 |
| `voice_models/` | 本机下载的语音模型。 | 不随源码提交；单独核实模型许可及获取方式。 |
| `.venv/`、`*/node_modules/`、`frontend/.output/` | 本机依赖与生成内容。 | 不提交到源码仓库；由安装/构建步骤生成。 |
| `README-WCE_FREE.md` | 本机历史说明，包含不适合公开的诊断信息。 | 已忽略；需要公开时先单独脱敏与复核。 |

根目录 [`.gitignore`](.gitignore) 是防误提交的辅助措施，不会删除历史记录，也不能阻止强制添加、压缩整个项目或从其他目录复制敏感文件。公开前应检查待提交清单、Git 历史、二进制资源和密钥扫描结果。

## 常见问题

**实时状态可用，但没有新消息？** 检查微信是否已登录并把消息同步到本机、账号和数据库路径是否匹配，以及实时监听和 SSE 是否正常。仅看到“可用”不能证明新消息已完整到达。

**左侧摘要和右侧消息不一致？** 先重新打开页面或使用手动刷新；再检查消息分片、数据库快照和后端错误。会话摘要按本地消息库计算，但不保证所有异常数据都能解析。

**找不到原图或语音？** 媒体可能不在本机、缺少与账号匹配的图片密钥，或需要可选模型/解码组件。联网获取原图可能涉及第三方服务及费用，以界面说明和实际服务规则为准。

**启动时要求原生组件？** 确认使用本文的 WCE_FREE 环境变量或桌面启动脚本，而不是直接运行默认原生路径。原生组件、自动安装包和 WCE_FREE 是不同运行路径。

**端口被占用？** 桌面批处理固定使用 10399；先停止占用该端口的旧工具实例。若需更换端口，需同时检查启动脚本、后端和前端代理配置，避免关闭不属于本项目的服务。

## 文档与致谢

- [逆向调查与本地实现总报告](docs/WeChatDataAnalysis-逆向调查与本地实现总报告.md)：调查过程、WCE_FREE、实时更新、Hook 风险及验证边界。
- [原生组件接口调查](docs/project-native-interface-research.md) 和 [Windows 有效期调查](docs/windows-native-validity-investigation.md)：历史构建的研究记录，引用前请核对适用版本并检查是否需要脱敏。
- [第三方声明](THIRD_PARTY_NOTICES.md)：部分依赖及素材说明；不保证已覆盖全部分发要求。

原项目与相关方案参考包括 [echotrace](https://github.com/ycccccccy/echotrace)、[WeFlow](https://github.com/hicccc77/WeFlow)、[wx_key](https://github.com/ycccccccy/wx_key)、[wechat-dump-rs](https://github.com/0xlane/wechat-dump-rs)、[oh-my-wechat](https://github.com/chclt/oh-my-wechat)、[vue3-wechat-tool](https://github.com/Ele-Cat/vue3-wechat-tool)、[wx-dat](https://github.com/waaaaashi/wx-dat)，以及 H3CoF6、Ritsu、recarto404、xiaoshengbao 等贡献者；具体使用范围和许可应逐项核对。

本项目为非官方工具，与微信及其关联主体没有隶属、授权或合作关系。项目根目录目前未发现明确的项目许可证文件；在确定代码与第三方组件的权属和再分发许可之前，不应将本地可运行等同于具备公开发布许可。
