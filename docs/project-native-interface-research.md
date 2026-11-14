# 项目架构与原生组件接口调查

调查日期：2026-11-11。当前仓库版本为 2.10.1；本文以本地源码、调用封装、构建配置，以及对本机现有 Windows 二进制的静态导出表检查为依据。没有运行未知二进制，也没有在文档中记录个人密钥或聊天正文。**接口用途由调用方可见代码推断，不等同于已知组件内部源码或确认兼容。**

对照版本：WeFlowBackup `e8f72c7`（2026-06-13）；其浅克隆位于 `output/research-weflow-backup`，该目录是研究副本，不作为本项目源码提交。当前 WeFlow 的第三方组件接口见 <https://github.com/hicccc77/WeFlow/blob/main/docs/third-party-components.md>。

## 1. 总览

WeChatDataAnalysis 是本地微信数据分析和导出应用，界面和主要业务代码公开，数据库、原生导出完整性等部分依赖另外构建的原生组件。README 描述 Windows x64 和 Apple Silicon macOS 的桌面开发模式；具体平台功能、微信版本和实时行为需要分别验证。

```text
Nuxt/Vue 前端 (frontend/)
    │ HTTP / SSE
    ▼
FastAPI 后端 (main.py → src/wechat_decrypt_tool/api.py → routers/)
    ├─ key_service.py → wx_key 等密钥获取组件
    ├─ wcdb_realtime.py → native_core_realtime.py
    │       └─ NativeCoreClient → wechatdb_client.dll ⇄ wechatdb_broker.exe
    │                                      └─ 加密数据库、查询、导出服务
    ├─ 朋友圈/聊天/媒体/统计/导出等 Python 服务
    ├─ img_helper.dll / VoipEngine.dll 等可选或特定能力
    └─ export_integrity.py → wce_integrity.pyd + native core 签名/封装

Electron 桌面端 (desktop/)
    ├─ 选择端口、设置环境变量、启动前端和后端
    └─ 校验并准备源码运行时，管理窗口和进程
```

箭头表示可见的调用关系；不代表 DLL 内所有实现细节均已公开。macOS 对应 `libwechatdb_client.dylib` 和 `wechatdb_broker`；不同平台的配套组件不完全相同。

## 2. 代码与数据路径

| 位置 | 功能 |
| --- | --- |
| `frontend/` | Nuxt 4、Vue 界面；朋友圈页面为 `frontend/pages/sns.vue` |
| `desktop/src/main.cjs`、`desktop/scripts/dev.cjs` | Electron 桌面进程、服务启动、窗口和开发模式 |
| `main.py`、`src/wechat_decrypt_tool/api.py`、`routers/` | Python 启动入口、FastAPI 应用和业务路由 |
| `wcdb_realtime.py` | 账号连接管理与兼容业务调用的 Python 门面 |
| `native_core_realtime.py` | 账号、密钥、查询、游标、联系人、群聊及朋友圈等业务适配 |
| `native_core_client.py` | `ctypes` ABI、结构体、状态码、查询和导出封装 |
| `native_core_broker.py` | broker 启动、endpoint、环境、生命周期及并发操作管理 |
| `sns_export_service.py`、`chat_export_service.py` | 内容、媒体及多格式导出 |
| `export_integrity.py`、`native_core_export.py` | 原生完整性模块、签名/验证和加密导出调用 |
| `key_service.py` | Windows `wx_key` 等密钥获取流程 |
| `sns_media.py`、`media_helpers.py` | 媒体路径、格式、解密和转换 |

典型数据流是：定位账号与 `db_storage` → 获取并校验密钥 → 打开数据库/读取或生成解密快照 → 业务解析 → 页面/API/导出。`output/.../sns.db` 等明文快照是私有数据，不应放进源码、测试夹具或 PR。

## 3. 当前 Windows 原生文件清单

| 文件 | 状态与已知职责 |
| --- | --- |
| `wechatdb_client.dll` | 不在常规源码目录中；本机 `output/source-native-runtime/` 有从已有临时运行时复制的版本。提供 `wce_*` C ABI，调用者是 `NativeCoreClient` |
| `wechatdb_broker.exe` | 与 client 配套的子进程；Python 管理启动、endpoint 和操作生命周期。其内部数据库与 IPC 实现源码未见于当前仓库 |
| `wechatdb_native_build.json` | 配套构建清单，记录 build ID、有效期、功能位、平台和签名策略；不是数据库引擎 |
| `wce_integrity.pyd` | Python 原生扩展；负责暴露导出 CSS/JS、资源路径、文件记录、封装等接口。仓库构建脚本称其源码为 private |
| `img_helper.dll` | `img_helper.py` 通过 `InitImgHelper`、`UninstallImgHelper`、`GetImgHelperError` 管理图片辅助 Hook；内部实现未确认 |
| `VoipEngine.dll` | `media_helpers.py` 调用 `wxam_dec_wxam2pic_5` 处理特定图片数据；不能仅凭文件名推断整个语音流程 |
| `wx_key` / `wx_key.dll` | 依赖或插件，用于数据库/图片密钥获取；本项目 Windows 调用见 `key_service.py`，另有独立上游 <https://github.com/ycccccccy/wx_key> |
| `WCDB.dll` | 旧 WeFlow 备份带有此文件；不是当前 `wechatdb_client.dll` 的同名替换件。腾讯 WCDB 上游：<https://github.com/Tencent/wcdb> |
| `SDL2.dll`、`msvcp140*.dll`、`vcruntime140*.dll` | 图形/运行库依赖；不能将它们当成微信数据库业务实现 |
| `weflow_wasm/*.js`、`.wasm` | 仓库现有的朋友圈媒体处理资源；其调用及分发许可证应逐项核对 |

macOS 还涉及 `libwce_integrity.dylib`、密钥捕获 helper、图片扫描 helper 等；公开路径和源码包装见 `src/wechat_decrypt_tool/native/macos/source/`、`desktop/src/source-native-core-bootstrap.cjs`。不应据 Windows 文件推断所有 macOS 组件一致。

当前本机的 source-public 构建清单记录的到期时间为 **2026-12-17 21:49:06 UTC+08:00**，仅适用于这套本机文件。构建文档 `docs/release-native-build.md` 描述生产组件每次构建 45 天有效期和签名；桌面层及 Python 还校验清单。修改清单并不能证明二进制本身会接受更改。

## 4. 当前 `wce_*` 客户端 ABI

权威可见声明：`src/wechat_decrypt_tool/native_core_client.py` 的 `_configure_abi()`；参数结构见同文件的 `_Wce*` `ctypes.Structure`。以下是功能分组，函数名来自源码及本机 client PE 导出表；并非 DLL 内部算法说明。

| 分组 | 导出函数 |
| --- | --- |
| 客户端版本和生命周期 | `wce_client_abi_version`, `wce_client_build_id`, `wce_client_create`, `wce_client_destroy`, `wce_client_get_status` |
| 授权与构建状态 | `wce_client_prove_license_challenge`, `wce_client_install_lease`, `wce_client_authorize`, `wce_client_security_notice` |
| 数据库和查询 | `wce_database_open`, `wce_database_close`, `wce_query_open`, `wce_query_fetch`, `wce_query_close` |
| 导出与签名 | `wce_export_begin`, `wce_export_write`, `wce_export_finish`, `wce_export_abort`, `wce_export_verify_seal` |
| 加密与解密导出 | `wce_export_encrypt_begin/write/finish/abort`；可选的 `wce_export_decrypt_begin/write/finish/abort` |
| 微信原生 ASR | `wce_native_asr_get_status`, `wce_native_asr_begin`, `wce_native_asr_poll`, `wce_native_asr_close`；受构建清单、平台和微信版本约束 |
| CDN 图片（静态导出表可见） | `wce_cdn_image_begin`, `wce_cdn_image_poll`, `wce_cdn_image_read`, `wce_cdn_image_close`；需要进一步核对调用者及协议，不能仅凭名称确认具体行为 |
| 内存和状态 | `wce_buffer_release`, `wce_status_message`；另有 `BridgeBootstrapProc` 导出，其用途待验证 |

Python 的必需/可选判定以 `_configure_abi()` 为准：基础 client/database/query/export 函数被要求存在；导出解密及 ASR 按完整函数组和清单判断；某些生产清单还要求验证 seal 的 ABI。所有权重要：通过 `_WceOwnedBuffer` 接收的库拥有内存需要按 Python 封装调用对应释放函数，不能假设可由调用方任意释放。

核心结构（字段顺序和类型必须以源码为准）：

- `_WceClientConfig`：结构体大小、ABI 版本、endpoint、连接超时。
- `_WceDatabaseOpenOptions`：结构体大小、key mode、UTF-8 数据库路径、密钥及长度、operation nonce、busy timeout、access。
- `_WceQueryOpenOptions`：数据库句柄、SQL、nonce；`_WceQueryFetchOptions`：查询句柄、行数/字节上限、nonce；`_WceOwnedBuffer`：数据指针和长度。
- `_WceRuntimeStatus`：broker PID、协议/许可状态、lease 到期、feature bits、build/device ID 等。
- `_WceExport*Options`：导出会话、内容分块、输出大小、nonce；另有原生 ASR status/begin/poll/close 结构。

功能位在 `NativeCoreFeature` 中：`DATABASE_READ = 1<<0`、`EXPORT = 1<<1`、`MEDIA_DECRYPT = 1<<2`、`NATIVE_ASR = 1<<4`。查询结果的实际行集编码由 `parse_native_query_page()` 解析；重现二进制协议时必须以该代码、字段长度及错误处理为准，不能把它假定为旧 WeFlow 的 JSON。

`native_core_broker.py` 通过子进程、endpoint 和受管理的操作计数维持进程生命周期，并处理数据库根目录、超时及受信任构建。`native_core_realtime.py` 在其上实现业务函数，如 `open_account`、`get_sessions`、`get_messages`、`open_message_cursor`、`get_contacts_compact`、`get_group_members`、`exec_query`、`get_sns_timeline`。该业务层有较多可复用源码，但当前直接依赖原生 client。

## 5. 导出完整性及其他调用

`export_integrity.py` 能见到 `wce_integrity` Python 方法调用：`export_css`、`asset_paths`、`integrity_sidecar_paths`、`runtime_js`、`gate_style`、`attribution_html`、`integrity_script_tag`、`record_bytes`、`record_file`、`seal_export` 等。HTML 导出会生成资源并附带完整性处理；native core 还提供 seal、验证和可选加密导出。方法列表不保证覆盖模块内部所有功能；实际 `.pyd` 的 PE 导出只有 `PyInit_wce_integrity`，Python 方法通过扩展模块注册，不会出现在普通 DLL 导出表中。

HTML、JSON、TXT、Excel 的业务生成主要在 Python；可以独立设计普通导出，但原有 seal/签名及加密格式互通、验证和密钥管理是另外的兼容性工作，不能声称替代实现与原文件签名兼容。

Windows 数据库密钥流程在 `key_service.py` 中调用 `wx_key.initialize_hook(pid)`、`poll_key_data()`、`get_status_message()` 和 `cleanup_hook()`；还会调用 `get_image_key()`。注意现有流程可能结束并重新启动微信，应在实现/测试前先确认具体调用链，避免中断用户会话。备份 `wx_key.dll` 的静态 PE 导出为 `InitializeHook`、`PollKeyData`、`GetStatusMessage`、`GetLastErrorMsg`、`CleanupHook`、`GetImageKey`；名称和 Python 包封装层并不等同。

## 6. WeFlowBackup：实际提供什么

仓库 <https://github.com/Nixer-2301/WeFlowBackup> 的 `resources/` 包含 Windows `wcdb_api.dll`、`WCDB.dll`、`wx_key.dll`，macOS/Linux 的对应二进制和 helper。静态 PE 检查：该版本的 `wcdb_api.dll` 有 86 个具名导出；`WCDB.dll` 有大量 WCDB C++ 符号。**这些是二进制，不是完整原生业务实现源码。**该备份中检索到的 C 文件主要是 `resources/image_scan_helper.c`，未找到 `wcdb_api` 的完整实现。

旧版 `electron/services/wcdbCore.ts` 使用 Koffi 绑定 C ABI，`wcdbService.ts` 和 `wcdbWorker.ts` 则处理 worker 调用。其业务接口主要返回 JSON 字符串：

```c
int32_t wcdb_init(void);
int32_t wcdb_shutdown(void);
int32_t wcdb_open_account(const char *path, const char *key, int64_t *handle);
int32_t wcdb_close_account(int64_t handle);
void    wcdb_free_string(void *ptr);
int32_t wcdb_get_sessions(int64_t handle, void **out_json);
int32_t wcdb_get_messages(int64_t handle, const char *username,
                          int32_t limit, int32_t offset, void **out_json);
int32_t wcdb_exec_query(int64_t handle, const char *kind, const char *path,
                        const char *sql, void **out_json);
int32_t wcdb_get_sns_timeline(int64_t handle, int32_t limit, int32_t offset,
                              const char *username, const char *keyword,
                              int32_t start_time, int32_t end_time, void **out_json);
```

其他接口族包括游标 `wcdb_open_message_cursor` / `wcdb_fetch_message_batch` / `wcdb_close_message_cursor`；联系人/群成员/头像；媒体与语音；SNS 用户与统计；数据库/表枚举；统计及年度报告；监视管道；以及消息、SNS 的写入/防撤回等。**必须把写入类操作与只读能力分开设计与验证。**完整签名可查备份 `wcdbCore.ts` 以及现行 WeFlow 第三方组件文档；接口版本可能不同。旧封装要求先调用 `InitProtection`，能否初始化、是否过期或匹配当前微信版本均未实测。

当前项目测试和打包规则将 `wcdb_api.dll`、`wcdb-sidecar.cjs` 等视为旧组件；当前 `wce_*` 和 WeFlow `wcdb_*` 的函数名、参数、句柄、返回数据和进程模型不同。**不可通过改名直接替换，也不应把接口描述误认为 DLL 源码。**

## 7. 可公开参考的方案

| 功能 | 可参考位置 | 注意 |
| --- | --- | --- |
| 数据库框架 | <https://github.com/Tencent/wcdb> | 是数据库框架，不是当前业务 DLL 的即插即用实现 |
| 密钥获取 | <https://github.com/ycccccccy/wx_key>；本机 `D:/gou/message/SIWX/siwx/strategies/` | 微信版本/平台差异大；只处理本人或明确授权的数据 |
| 数据库解密 | 本机 `D:/gou/message/SIWX/siwx/sqlcipher.py`、`extract.py` | 快照、WAL 和密钥验证需独立测试；不能默认等同在线读库 |
| 联系人、聊天、朋友圈 | 当前项目 `native_core_realtime.py`、`routers/sns.py`；SIWX `sns.py` | 应构建去标识化测试库，检查分片、分页、消息类型、时间戳和 XML 变体 |
| 图片和朋友圈媒体 | 当前 `media_helpers.py`、`sns_media.py`；SIWX `media.py`、`sns_cdn.py`、`sns_isaac64.py` | 聊天图片和朋友圈媒体是不同路径；覆盖率和密钥来源需验证 |
| 语音 | 当前 `pilk`、可选 `faster-whisper`/`sherpa-onnx` 依赖；SIWX `voice.py` | 解码与语音识别是不同功能，原生微信 ASR 不等于本地模型识别 |
| HTML / 文件导出 | 当前 Python 导出服务、SIWX `sns_export.py` | 自建普通导出不自动兼容原项目私有签名格式 |

许可证不能混为一谈：WeFlowBackup 的 `LICENSE` 为 CC BY-NC-SA 4.0；本机 SIWX 的 `LICENSE` 含 AGPL-3.0 文本及附加非商业条款，其 README 也有相关说明。第三方组件有各自许可，不能假定备份仓库的许可证覆盖每个二进制或可无条件并入本项目。直接复制、修改、再分发前应逐项核对来源、权利及兼容性；独立实现应记录所依据的接口和测试来源。

## 8. 建议的复刻边界与验收

1. **确定目标**：优先 Windows x64、本人数据、只读快照；先定义业务级 Python 接口，而不是一开始复刻 `wce_*` 全 ABI 或私有 IPC。
2. **最小数据链**：账号发现 → 显式提供或取得密钥 → 对加密库和 WAL 创建一致快照 → 解密 → `sqlite3` 查询 → 会话/消息/联系人/朋友圈页面。
3. **稳定性**：构建合成数据库与脱敏测试样本；检查 64 位 ID、分片、分页、编码、WAL 未提交帧、并发写入、损坏页、错误密钥和多账号隔离。
4. **导出和媒体**：四种普通导出、联系人备注、朋友圈点赞/评论；分别验证聊天图片、朋友圈 CDN、语音解码。完整性格式和原有加密归档兼容独立排期。
5. **实时替代**：先测量增量快照延迟和一致性，再评估 WCDB/SQLCipher 在线只读连接及隔离进程。文件监控不等于事务一致的实时读取。
6. **可插拔适配**：围绕 `wcdb_realtime.py` 的业务方法定义可测试的后端协议，通过配置选择原生或独立实现；不把原生库的有效期、签名和私有密钥设计误当成数据处理所必需的算法。

未完成验证：各二进制的完整内部算法与来源、WeFlow 旧 DLL 对当前微信版本和当前时间的可用性、全部平台/数据库 schema、原有签名和加密导出格式的互通、商业发布的许可证兼容性。本文是调查与接口地图，不表示这些替代实现已完成。
