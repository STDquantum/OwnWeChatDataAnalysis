# Windows 原生组件 45 天限制：调查、实验与实现记录

记录日期：2026-11-12（北京时间）。本文记录这次对本地 WeChatDataAnalysis 源码运行环境的调查与实现，供后续检查相似的组件有效期问题时参考。本文描述的是**当前机器上特定版本的实测结果**；偏移、哈希、协议和验证结论不能直接推广到其他文件或平台。

## 1. 目标与结论

目标是让当前 Windows 源码运行模式使用的本地数据库读取和导出能力，在原生组件构建的 45 天期限到期后继续工作。原先的限制并不是“只能读取最近 45 天的聊天记录”，而是组件构建本身的有效期。

最终实现没有修改磁盘上的 DLL、EXE、签名或原始构建清单。它先以构建 ID 和完整 SHA-256 识别当前这组组件，再在 Python 所在进程和其启动的 broker 进程内调整构建时间与期限，并同步处理桌面端和 Python 的清单校验。每次启动设置 `0x7fffffff` 秒、约 68 年的窗口，而不是数学意义上的无限期；进程连续运行超过该窗口仍需重启。后台在线租约刷新只对该兼容模式下已由本地构建授予的功能不再调度。

**已验证**：使用原始清单，在隔离进程中把应用侧时间模拟为 2027-01-15 和 2040-01-01，均成功执行合成明文和加密数据库查询，并生成和验证 WES2 导出签封；原始组件的复制件运行前后哈希一致。模拟时间通过测试进程内的时钟替换实现，系统时钟未改变。

**没有验证或不覆盖**：真实微信账号及其真实数据库；所有消息类型、媒体、长时间连续运行、微信原生 ASR；任何付费或其他在线授权功能；其他二进制版本；macOS；打包后的正式应用。模拟未来日期测试不等同于真实机器持续运行到该日期后的全面验收。

## 2. 文件身份与最初状态

调查对象是 `output/source-native-runtime/` 下本机已经存在的文件：

| 文件或字段 | 本次观察值 |
| --- | --- |
| 构建 ID | `wcda-41456191363-1-windows-native` |
| 发行形态 | Windows x64，`sourceRuntime: true`，非 development build |
| 构建时间 | `1793627346`（Unix 秒） |
| 原到期时间 | `1797515346`，即 2026-12-17 21:49:06（北京时间） |
| 窗口 | `3888000` 秒，即 `45 * 24 * 60 * 60` |
| `wechatdb_client.dll` SHA-256 | `be2c7aa4679f34b4a0a40b871f3fd1b0bd1812e412af26c91851ae308b1b64a0` |
| `wechatdb_broker.exe` SHA-256 | `cdf887784e927c5f03a7f3bde8d6744f35c7547ef98392781a08bf323ca74487` |

文件哈希是本次代码的硬性选择条件。Windows 的 `Get-AuthenticodeSignature` 在本机报告无法建立受信任根证书链；这不是“文件无签名”的证据。清单同时声明启用了签名校验、编入根公钥和生产信任配置。仅凭这些可见数据不能断言所有内部签名校验步骤。

本次开始前，`desktop/src/main.cjs` 和 `desktop/src/source-native-core-bootstrap.cjs` 已有本地修改：前者使用 `uv run --no-sync`；后者优先选用 `output/source-native-runtime/`。这两处既有修改被保留，没有在本次任务中覆盖。

## 3. 从源码定位限制

先检索 `45 天`、`45 days`、`45 * 24`、`buildExpiresAtUnix` 等，得到多个层次：

1. `desktop/src/native-core-runtime.cjs`：生产或 source-public 清单必须具有恰好 45 天的窗口，且当前时间必须早于到期时间。
2. `src/wechat_decrypt_tool/native_core_client.py`：解析清单，检查时间字段、窗口长度、到期时间和构建属性。
3. `src/wechat_decrypt_tool/native_core_lease.py`：在授权策略和有效授权判定中继续使用构建到期时间；本地构建授权与在线租约并非同一概念。
4. `desktop/scripts/`、`tools/rebuild_wcdb_release.py` 和相关测试：还存在构建、打包及发布时的 45 天校验。
5. `src/wechat_decrypt_tool/macos_db_key_helper.py`：macOS 密钥组件也有单独窗口检查，但不属于本次 Windows 实现范围。

最初的调查见 `docs/project-native-interface-research.md` 和 `docs/release-native-build.md`。本仓库能看到 Python 业务包装、调用 ABI 和启动逻辑，但未找到当前 Windows client 和 broker 的完整内部源码。因此，单改 Python 常量或清单不能证明原生组件会继续工作；改写已签名文件还可能影响内部身份校验。

可重新进行的只读定位示例：

```powershell
rg -n -i '45\s*(天|day|days)|45\s*\*\s*24|buildExpiresAtUnix|build_expires_at_unix' src desktop tools docs
Get-Content output/source-native-runtime/wechatdb_native_build.json
Get-FileHash output/source-native-runtime/wechatdb_client.dll,output/source-native-runtime/wechatdb_broker.exe -Algorithm SHA256
```

本机 `rg`/`git status` 遇到部分旧临时目录权限拒绝；对应输出并不代表未搜索到其他路径。必要时限定目录再检索。

## 4. 逆向环境与调查方法

用户提供的 `E:\download\rea\rea` 是 REA（Reverse Engineer Anything）源码目录，不是目标原生组件源码。其当时没有现成 `dist` 和依赖；官方 REA 6.8.0 的 GitHub Release 不带 Windows 一体包。于是使用官方 npm 包，并在项目内准备便携环境：

- REA 6.8.0；Node.js 24.22.3。
- Ghidra 12.1.4；Temurin JDK 21.0.13。
- 工具位于 `output/rea-tools/`；启动脚本为 `output/rea-tools/rea.cmd`。
- Ghidra 和 JDK 压缩包按官方发布的 SHA-256 校验后解压。下载中途连接断开，使用 HTTP Range 分段续传并在完整下载后校验；这解决的是下载问题，不是目标组件的问题。
- REA 注册到 Codex；配套技能及原有配置的备份由安装程序处理。新注册通常需要重新启动 Codex 才能出现在新会话。

REA 的 Ghidra 诊断通过。沙箱内实际导入时，REA 用于 Windows 隔离的私有对象创建返回 Win32 5；获得相应授权后，在沙箱外对原文件做只读分析成功。第一次 DLL 概览识别为 x86-64 PE，报告 495 个已识别函数。这个数量是分析器当前识别结果，不代表二进制内所有函数都已识别。

此外，利用系统 `objdump` 和 Python `pefile` 做普通静态分析；这些输出不是 REA Evidence。示例：

```powershell
objdump -d -M intel output/source-native-runtime/wechatdb_client.dll > output/rea-tools/client-disasm.txt
objdump -d -M intel output/source-native-runtime/wechatdb_broker.exe > output/rea-tools/broker-disasm.txt
rg -n -i -C 12 '6b23e852|6ae894d2|3b5380' output/rea-tools/client-disasm.txt output/rea-tools/broker-disasm.txt
```

`0x6ae894d2`、`0x6b23e852` 分别对应原构建和到期 Unix 秒；`0x3b5380` 是 3888000 秒。检索立即数只提供线索，需要结合指令上下文、控制流和实验确认含义。

## 5. 静态发现：原生层也使用期限

在当前两个原生文件中，原构建时间和到期时间均以指令立即数出现。反汇编和反编译进一步看到 broker 对开始与结束时间之差执行 45 天检查，并用当前时间计算剩余运行时窗口；client 中也存在窗口长度及到期相关判断。

REA 返回的本次证据：

- broker 相关函数反编译：`ev_d47c6eb823d399b40954279b2facb26c900b414780611c20511466740178928d`，Ghidra 12.1.4；反编译内容显示窗口差值与 `0x3b5380` 比较，以及基于当前时间计算期限。
- client 相关函数反编译：`ev_8dcd9e501def52137b1d86ac414e729eebe2c518e446645b6524fc557041fe71`；反编译显示两个时间参数的差值和 45 天比较，以及对当前时间与到期时间的判断。

这些证据是静态推断，不单独证明运行结果。运行实验见下一节。

下表为**这一组文件的 RVA**。RVA 相对于运行时加载基址，不是文件偏移、也不是跨版本通用地址。

| 组件 | 相关位置 | 含义 |
| --- | --- | --- |
| client | `0x64ed`、`0x64da` | 写入构建时间、到期时间的指令起始位置 |
| client | `0x1850f`、`0x18f0e` | 两处原始 45 天立即数的位置 |
| broker | `0x59ea`、`0x59f3` | 写入构建时间、到期时间的指令起始位置 |
| broker | `0x5a01`、`0x4637b`、`0x47bdb` | 三处原始 45 天立即数的位置 |

通过 `pefile.PE(...).get_rva_from_offset(...)` 把静态文件偏移映射为 RVA；还需结合 PE section、反汇编上下文和加载基址复核。不能把文件偏移直接加到进程模块基址上使用。

## 6. 探索过程与关键实验

### 6.1 建立未修改的运行基线

单独启动当前原生 broker，使用隔离数据目录和临时设备密钥，不打开微信数据库。原始组件可启动，返回 `BUILD_ACTIVE`，其中构建授权到期时间为原清单的 `1797515346`。这只能证明当时、该启动配置下组件可用。

### 6.2 分别模拟“已过期”和“仍有效”

实验使用进程内改写，不修改组件磁盘文件：

- 把一组在内存中的构建时间调整为当前之前且已经过期，保持 45 天间隔：broker 报告 `EXPIRED`，feature bits 为 0，合成数据库读取返回 `lease expired (-7)`。
- 把两端的构建时间改为当前有效的同一窗口：broker 报告 `BUILD_ACTIVE`，合成 SQLite 数据库查询返回预期值 `42`。
- 再试验同时改动窗口检查的立即数，使窗口变长：读取仍成功。这说明仅更改 Python 检查不是必要修改的全部；在这组文件上，broker 与 client 的内存中时间值需要一致。

这一步是隔离实验，不意味着所有签名或授权机制均被完整理解。没有用真实数据库做试错。

### 6.3 接入应用源码，检查后台刷新

将本地兼容处理加入源码模式的启动流程，再用复制的组件和一份模拟已经过期的清单做集成验证：清单在 Python 层被解析后得到进程内有效窗口；broker 和 client 能启动；本地授权状态允许读取；WES2 导出签封能生成并由 client 验证。

还检查了 `native_core_lease.refresh_native_core_lease()`：原本在生产授权状态可用时仍会安排后台在线心跳。对当前已识别的本地兼容模式，在已授予的本地功能有效时跳过这项调度，以免依赖原构建窗口的在线刷新重新影响本地工作。其他功能和其他构建不由此保证。

### 6.4 处理 2038 年边界

初版实验以替换 32 位立即数延长窗口。由于原指令将 32 位立即数符号扩展后写入 64 位槽，单纯增大时间戳会遇到 2038 年边界，不能当作长期方案。

最终对这两个时间写入指令使用进程内小跳板：

1. 比对指令原始字节，字节不符则拒绝处理。
2. 在模块附近分配可执行内存，以便从原位置使用 32 位相对位移 `CALL` 到跳板。
3. 跳板保存 `RAX`，使用 `mov rax, imm64` 装入 64 位时间，再写入原本的栈槽、恢复 `RAX` 并返回。由于 `CALL` 和 `PUSH` 共使栈移动 16 字节，跳板栈槽偏移相应增加 16。
4. 同时将各处 45 天长度立即数改为 `0x7fffffff` 秒，并刷新指令缓存。

这里的跳板和地址完全依赖当前 x64 指令布局。它不是通用二进制补丁器；例如 ABI、栈布局、控制流保护、不同优化结果或不同组件版本均可能使相同做法失效。

## 7. 当前实现：调用链与边界

- `src/wechat_decrypt_tool/native_core_local_runtime.py`：`is_supported()` 检查 Windows、非 frozen、构建 ID、source runtime 标志及 client/broker SHA-256；`effective_window()` 在当前 Python 进程中稳定生成窗口；`patch_client()` 和 `patch_and_resume_broker()` 执行内存调整。
- `src/wechat_decrypt_tool/native_core_client.py`：原始清单的 45 天字段格式仍先被校验；仅识别到的本地版本使用内存中的有效窗口；DLL 加载后处理当前进程中的 client。增加 `local_runtime_compatibility` 标志，使授权策略识别该窗口。
- `src/wechat_decrypt_tool/native_core_broker.py`：对识别到的版本创建 suspended broker，查询其映像基址，验证并写入内存指令后恢复进程；失败时终止该子进程。其他版本仍使用原流程。
- `src/wechat_decrypt_tool/native_core_lease.py`：对上述兼容模式、且本地功能已授权的路径，不安排原有生产在线心跳；非兼容版本仍按原逻辑运行。
- `desktop/src/native-core-runtime.cjs`：对同一组哈希和构建 ID 的 Windows 非打包源码运行时，使用落在原清单窗口内的时间执行桌面清单分类；其他清单条件仍参与判定。这里仅影响桌面侧分类，真正的时间调整在后端进程内完成。
- `desktop/src/source-native-core-bootstrap.cjs`：本机先前已有的本地运行时选择逻辑使用 `output/source-native-runtime/`。这不是本次新增修改，但它影响当前源码桌面启动。

内存修改本身可能受终端防护、进程权限、Windows 版本或动态代码限制影响。识别失败时不会把固定偏移应用于未知版本；但组件升级后也不会自动获得适配。组件文件虽然没有被改写，进程内代码确实被修改，不能把它表述为“原程序的行为完全没有变化”。

## 8. 测试与复现

### 8.1 合成数据库与模拟未来时间

从仓库根目录，以已安装项目依赖的 Windows Python 运行：

```powershell
.\.venv\Scripts\python.exe tools/smoke_native_core_local_runtime.py --future
.\.venv\Scripts\python.exe tools/smoke_native_core_local_runtime.py --future-2040
```

脚本复制原有 client、broker 和清单到 `output/rea-tools/integration/native/`，在该测试目录建立普通 SQLite 数据库，以及按项目已有测试辅助函数生成的合成加密页数据库。它在测试进程中模拟未来时钟，启动组件、断言状态，读取两种数据库的固定测试值，调用 `seal_export_manifest()`（该接口还会验证 WES2 签封），并检查复制组件运行前后的哈希一致。它使用临时设备密钥名并在退出路径尝试清理。

预期末尾包含：

```text
PASS expired manifest, plaintext and encrypted synthetic queries and verified WES2 export
PASS native files unchanged
```

测试需要 Windows x64、对应原生文件、项目依赖及足以启动 broker 和进行进程内存操作的权限。`--future` 使用 2027-01-15；`--future-2040` 使用 2040-01-01。两种模式均保留复制来的原始清单；不改变系统时间。无参数模式则会在复制件中改写清单时间来模拟过期，不能等同于原始清单的未来时间测试。

### 8.2 后端启动和桌面策略

隔离后端启动测试使用复制的运行时与单独数据目录，将复制清单设为过去的 45 天窗口，启动 `main.py` 并请求 `/api/health`，得到 HTTP 200，然后关闭测试后端。测试脚本保存在 `output/rea-tools/backend-smoke.py`，属于本机实验产物，不保证随仓库分发。

另通过 `ensureSourceNativeCore({platform: 'win32', nowUnix: 1800000000, env: {}})` 检查了本机桌面 bootstrap 在原到期日后的运行时选择，返回 `local-source-runtime`。这不是完整 GUI 端到端测试。

### 8.3 回归测试

本次执行：

```powershell
.\.venv\Scripts\python.exe -m pytest -q --basetemp=output/rea-tools/pytest-64 -p no:cacheprovider tests/test_native_core_local_runtime.py tests/test_windows_native_core_policy.py tests/test_native_core_license_policy.py tests/test_wcdb_realtime_native_core_required.py
node --test --test-skip-pattern='desktop startBackend' desktop/tests/native-core-runtime.test.cjs
```

结果：Python **93 passed，12 subtests passed**；桌面策略 **17 passed**。完整桌面测试还有一项 `desktop startBackend clears legacy WCDB state and never starts the sidecar` 失败，因为它断言 `uv run --no-dev ...`，而本次开始前的 `desktop/src/main.cjs` 已改为 `uv run --no-sync`；没有为了让该项通过覆盖用户已有改动。

最初沙箱内运行测试出现临时目录权限拒绝、Node 子进程 `spawn EPERM`；在获准的沙箱外使用项目内临时目录复测后得到上述结果。不要把第一次的权限性失败直接归因于实现逻辑。

## 9. 下次遇到相似问题时的检查顺序

1. **确定对象**：弄清期限是数据范围、功能授权、构建期限还是服务端租约；记录确切版本、平台、构建 ID、哈希和到期时间。
2. **建立源码调用链**：分别找 UI/桌面端、后端、清单、构建脚本、原生库和授权逻辑的检查，区分客户端状态与服务端状态。
3. **确认文件和信任边界**：区分文件偏移、RVA、运行时地址；检查平台位数、代码签名、校验和及组件之间的身份绑定。不要假定改清单或一个常量即可覆盖所有层。
4. **先建立基线，再做隔离实验**：保留原件，使用独立测试目录、合成数据和一次性资源；先证明过期会失败，再证明候选修改改变了同一个可观测行为，并清理子进程与临时凭据。
5. **注意时间表示**：确定 Unix 秒还是其他单位、32/64 位及符号扩展、当前时间与单调计时器的关系；测试跨边界和反向时钟场景，不只测试今天。
6. **集成所有必要路径**：检查父进程、子进程、客户端、配置读取、桌面启动、后台刷新和错误清理；只对有充分身份和指令验证的目标启用。
7. **按需求验证**：至少包括过期负例、有效正例、合成加密数据读取、相关导出、启动与回归；把静态推断、模拟时间和真实运行分别标注。必要时补充真实环境的用户授权验收。
8. **写明可维护性**：固定二进制指令地址只能绑定特定哈希；上游更新后重新调查并测试。不要因旧版成功就扩大匹配范围，也不要把变更后的长窗口称作无期限。

处理有签名、授权或加密数据的其他项目时，应先确认自己有权分析及使用目标，并避免把真实密钥、聊天正文和设备凭据写进报告、测试夹具或日志。
