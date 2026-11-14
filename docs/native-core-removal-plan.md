# Native-core 私有化回退移除计划（续作清单）

> 本文件记录「彻底移除非 clean-room 的 native-core 回退路径」重构的进度、剩余阶段、
> 文件清单与风险约束，便于中断后接续。clean-room（`wce_free`）后端必须完整保留、不受影响。

## 1. 背景与范围

- 上游 issue：`LifeArchiveProject/WeChatDataAnalysis` **#139**（标题：源码运行 2.3.0 缺少核心 DLL，无法启动）。
  开发者明确：仓库刻意不包含以下私有化三件套，并非发布遗漏：
  - Windows：`wechatdb_client.dll`（`wce_*` C ABI 客户端）、`wechatdb_broker.exe`（配套子进程）、`wechatdb_native_build.json`（构建清单）
  - macOS：`libwechatdb_client.dylib`、`wechatdb_broker`、`wechatdb_native_build.json`
- 本地 `src/wechat_decrypt_tool/native/` 目录内这三个二进制**不存在**；这些旧 ABI 封装在本地无法运行。
- 另有 #104 已 retired 的独立 ASR 制品（`native/wechat_native_asr_bridge/`、
  `wechat_native_asr_manifest.json`、`wechat_native_asr_python_transport.py`、
  `wechat_native_asr_weixin_hook.dll`）——本地 grep 残留为 0，无需处理。
- **clean-room 替代模块（必须保留）**：`wce_free_backend.py`、`wce_free_crypto.py`、
  `wce_free_msgparse.py`、`wce_free_realtime.py`、`wce_free_realtime_service.py`、`wce_free_integrity.py`。
- 默认开关：`src/wechat_decrypt_tool/__init__.py` 内 `WCE_FREE_BACKEND=1`、`WCE_FREE_DECRYPT=1`。

### 不在本次移除范围（本地二进制仍在，保留）

- `wce_integrity.pyd`（6.97 MB）、`img_helper.dll`、`VoipEngine.dll`
- `macos/universal/libwx_key.dylib`、`macos/universal/image_scan_helper`
- `SDL2/msvcp140*/vcruntime140*` 运行库、`weflow_wasm/*`
- wx_key 独立上游：`https://github.com/ycccccccy/wx_key`；`tools/key_wheels/README` 指向 `https://github.com/H3CoF6/py_wx_key/releases/`

## 2. 测试基线（清理前序）

- 全量：**93 failed / 1617 passed / 23 skipped / 9 errors / 356 subtests passed**。
- 本轮 P1 后回归：`test_export_integrity.py`、`test_contacts_export.py`、
  `test_account_archive_cross_platform.py`、`test_wce_free_refresh.py` → **35 passed, 4 subtests passed**，无新增回归。
- 本轮剥离后全量对账：**138 failed / 1572 passed / 23 skipped / 16 errors / 346 subtests**。
  增量（failed +45、passed -45、errors +7）经逐文件甄别：全部落在已登记 native 专测、patch 已删符号的
  P6 夹具、旧签名/旧断言的导出 HTML 组，以及环境性 voice/临时目录用例；未发现 decrypted 路径新回归。
  期间修复两处前序剥离半断开的运行时回归（见 P6 段末"本轮修补"两条）。
- 测试运行：项目根 `.venv\Scripts\python.exe -m pytest tests ...`（Python 3.11.13，pyproject 要求 >=3.11；
  不可用 `D:\conda\env3.10`）。git.exe 不在 PATH。

## 3. 已完成（P1：入口 native 初始化 + telemetry 埋点摘除）

编译通过；业务侧已无 `record_product_event` / `shutdown_product_telemetry` 引用（仅剩待删 native_core 模块内部）。

改动文件：

- `main.py`
  - 删除 `from wechat_decrypt_tool.native_core_client import configure_native_core_entrypoint`
  - `main()` 内非 clean-room 初始化分支改为一句 `print("native core: 不加载（仅 wce_free clean-room 后端）")`
  - `os` 仍被 reload 判断使用，保留。
- `src/wechat_decrypt_tool/backend_entry.py`
  - 删除 `if WCE_FREE_BACKEND != "1"` 的 lazy import + configure 调用；删除未再使用的 `import os`。
- `src/wechat_decrypt_tool/api.py`
  - 删除 telemetry import（`record_product_event` / `shutdown_product_telemetry`）
  - 删除 `_ASYNC_EXPORT_PATHS` / `_SYNC_EXPORT_PATHS` / `_USAGE_EVENT_PATHS` 三常量
    与 `_record_content_free_product_events` 中间件
  - 删除 `_startup_native_core` startup 回调；shutdown 段删除 `shutdown_product_telemetry()`
  - `Request` / `FileResponse` import 仍被 `_log_server_errors` 使用，保留。
- `src/wechat_decrypt_tool/chat_export_service.py`
  - 删除 telemetry import；`_run_job_safe` 删除 `outcome` 局部变量、两处赋值、finally record 块；
    删除 `report_outcome` 形参与调用点 `report_outcome=False`。
- `src/wechat_decrypt_tool/sns_export_service.py`
  - 删除 telemetry import；删除 `outcome` 初始化/赋值与整个 finally record 块。
- `src/wechat_decrypt_tool/routers/account_archive_export.py`
  - 删除 telemetry import；删除成功段 `record_product_event("export_completed")` 与失败段 `record_product_event("export_failed")`。

## 4. 已完成（P2：纯账号名/wxid 工具迁出 wcdb_realtime）

- `src/wechat_decrypt_tool/account_identity.py`
  - typing import 补 `Mapping`
  - 新增 `normalize_native_account_name`、`_derive_native_wxid`、`resolve_account_native_wxid`
    （后者在缺 `db_storage_dir` 时 lazy `from .media_helpers import _resolve_account_db_storage_dir`）
  - `__all__` 补两项。
- `src/wechat_decrypt_tool/wrapped/__init__.py`：`_normalize_native_account_name` 改引 `..account_identity.normalize_native_account_name`。
- `src/wechat_decrypt_tool/chat_search_index.py`：`resolve_account_native_wxid` 改引 `.account_identity`。
- `src/wechat_decrypt_tool/routers/favorites.py`：`resolve_account_native_wxid` 改引 `..account_identity`；
  `WCDB_REALTIME`、`exec_query as _wcdb_exec_query` 暂仍来自 `..wcdb_realtime`（P3/P5 处理）。
- 补充切换（同属 P2）：
  - `src/wechat_decrypt_tool/chat_export_service.py:29` 与 `routers/chat.py:16`
    的 `resolve_account_native_wxid as _wcdb_resolve_account_native_wxid` 也改引 `account_identity`（保留别名，调用点不动）。
- `wcdb_realtime.py` 内旧定义保留供内部 realtime 连接与旧测试使用；P5 删模块时一并移除。
- 注意：`test_chat_account_avatar_identity.py:12` 仍从 `wcdb_realtime` 导入 `resolve_account_native_wxid`，
  P6 改引 `account_identity`。该文件两个 realtime 用例当前失败（`source="realtime"` 被降级 decrypted、夹具无消息库），
  属既有 native 路径失败，留 P6 处理。

## 5. 剩余阶段（P3–P8）

### P3：剥离 routers / autosync / search_index 的 realtime 回退分支

clean-room 下业务查询走解密明文库（wce_free 生成的明文副本 + WAL 贴页）；各路由的 realtime 分支需删除或改写为 decrypted。

**剥离模式（照 general.py 样板执行）**：
- realtime 源类 / 连接辅助 / `exec_query` 反查函数整体删除；双源抽象收口为只开 decrypted SQLite。
- realtime 昵称/头像补充删除，未解析项保留 username 兜底。
- `source` Query 参数与 `auto|realtime|decrypted` 枚举保留以兼容前端，后端忽略 realtime 并映射到 decrypted。
- 每剥离一个路由：`py_compile` + 跑对应业务测试，确认相比基线无新增回归。

**进度**：
- ✅ `routers/general.py` 已剥离。删除：`_WCDBDatabaseSource`、`_RowsCursor`、`_DictRow`、
  `WCDBRealtimeHTTPError`、`_open_realtime_db_source`、`_account_has_realtime_source`、
  `_load_wcdb_display_names_best_effort`、`_iter_realtime_message_db_paths`、
  `_lookup_messages_for_requests_realtime`、死函数 `_quote_ident`；
  `_open_db_source` / `_open_general_source` / `_general_context` / finder-sns 映射 / contact 反查统一走 decrypted。
  验证：`test_general_friend_verifications`、`test_general_payment_status`、`test_biz_source_auto`、
  `test_contacts_query_fallback` 共 15 passed。
- ✅ `routers/biz.py` 已剥离。收口 `_connect_biz_source` 恒返回 `("decrypted", None, "")`；
  删除 `_is_biz_realtime_available`、`_exec_realtime_query`、`_resolve_realtime_name2id_user_column`、
  死函数 `_sql_literal`、`_pick_case_insensitive_value`；`_iter_biz_message_db_paths` 只 glob account_dir；
  `_find_biz_message_db_for_table` 去 rt_conn/realtime 分支；三个查询函数（list/messages/pay_records）
  realtime 反查、realtime 昵称/头像补充、realtime→decrypted 回退块全部删除，保留 SQLite decrypted 路径；
  `_coerce_realtime_blobish_content` 为通用 BLOB/HEX 归一，decrypted 路径复用，保留。
  验证：编译 0 失败；`test_biz_page_refreshes...` 前端静态断言通过。
  ⚠️ `test_biz_source_auto.py` 前两个 `test_biz_list_auto_...` / `test_biz_messages_auto_...` 是纯 native
  realtime 夹具（patch `WCDB_REALTIME`/`_wcdb_exec_query`/`_resolve_account_db_storage_dir`，断言 source=realtime），
  随剥离失效，归 P6 改写为 decrypted SQLite 夹具或删除。
- ✅ `routers/import_decrypted.py:822-830` 已剥离：删除导入前 `WCDB_REALTIME.disconnect` 断开 native
  缓存句柄的 try 块（clean-room 无 native 句柄）；编译 0 失败，无 wcdb 残留引用。
- ✅ `routers/chat_realtime_sse.py` 已剥离：仅保留 clean-room SSE 早返回分支（`wce_free_realtime_service`
  `ensure_engine`/`iter_events`）；删除 native WCDB 分支整段 `gen()` 及专用辅助
  `_read_native_sessions`/`_conversation_metadata`/`_message_page`/`_new_messages`/`_initial_cursor`/
  `_message_local_id`/`_session_*`/`_json_default`/`_sse_data`；路由路径与参数不变。无测试引用被删辅助。
- ✅ `routers/favorites.py` 已剥离：`get_favorite_voice` 语音库去掉 realtime 探测；回填函数
  `_attach_original_messages` 已改写为 decrypted SQLite 反查——`ensure_connected`/`db_storage_dir`/
  `_wcdb_exec_query`/rt_conn 全部移除，改用 `_iter_message_db_paths(ctx.account_dir)` 遍历明文库、
  sqlite3 直连（Row factory）、`account_identity_candidates` + `resolve_account_self_rowid`
  解析 self rowid、`resolve_account_native_wxid(ctx.account_dir)` 取 self_username；SQL server_id
  改占位符 `?` 防注入；整删死函数 `_quote_identifier`；头部摘掉 `wcdb_realtime` 与
  `chat_realtime_reader`（`_account_username_candidates`/`_sql_literal`）依赖。
  验证：编译 0 失败；decrypted 用例 10 passed；残留 3 个 `test_realtime_*` 专测归 P6。

仍引用 `WCDB_REALTIME` / `exec_query` / realtime 展示名/头像/会话 的文件：

- `routers/chat.py`（79 处，最大头，下一批次逐端点剥离；import 块 101-114：
  `WCDBRealtimeError`、`WCDB_REALTIME`、`close_message_cursor`、`exec_query`、`fetch_message_batch`、
  `get_avatar_urls`、`get_contact`、`get_display_names`、`get_group_members`、`get_group_nicknames`、
  `get_messages`、`get_sessions`、`open_message_cursor`）。触点分类：
  消息列表/新消息/回填实时查询（341/365/1738/1788/1855/5900/6581）、会话列表（2602/4738）、
  群昵称/成员补充（446/461）、展示名/头像补充（3989/4339/4346/4985/5065/7401/8135/8224）、
  连接状态/失败探测（697/731/904/928/944/990/4402/4977）、游标/批量读取装配（5952-6014/6086）、
  断开清理（4596）、身份 wxid（4412/5252/6605/8007/8521/8715，其中
  `resolve_account_native_wxid` 已迁自 account_identity，是 clean-room 工具，**保留**）。
  ⚠️ 第 19 行 `_wcdb_resolve_account_native_wxid` 别名虽带 wcdb 前缀，但来自 account_identity，
  非 native 依赖，剥离时勿删。
- ✅ `routers/chat_media.py` 已剥离：删除 wcdb_realtime import（83 行）；头像 WCDB fallback 移除，
  `_resolve_avatar_remote_url` 仅读 contact.db，`prefer_realtime` 参数与调用点实参一并去除；
  视频 realtime-hardlink 两函数（`_resolve_video_file_token_from_realtime_hardlink` /
  `_resolve_video_path_from_realtime_hardlink`）连同 TTL 缓存常量整删，两处视频兜底块（thumb/非 thumb）
  移除，主路径 hardlink-lookup → fast-probe → deep-scan 保留；图片 md5 realtime 反查
  `_lookup_image_md5_by_server_id_from_realtime_messages` 与路径枚举
  `_iter_realtime_message_db_paths_for_lookup` 整删，CDN info `_lookup_image_cdn_download_info`
  实时 WCDB 段移除仅留静态 message_*.db；随之失效的 `_sql_quote`/`_quote_sql_identifier`/
  `_pick_row_value` 死函数一并清除。兼容字段 `realtimeMessageMd5Found=False`、source 枚举
  `realtime` 保留对齐前端契约。
- 🟡 `routers/sns.py`：已剥离 `_get_sns_covers` 的 WCDB 封面兜底（仅留本地 decrypted sns.db，
  `prefer_realtime` 参数与调用点实参移除）；`api_sns_self_info` 的 WCDB 昵称补充块移除，
  简化为仅保留 source 枚举校验。sns media 49 passed。
  ⏳ 剩余：时间线列表双源 realtime 分支（`_list_from_wcdb_snstimeline_table` 2589、主列表函数
  2789/2820/2881/3097/3135/3145）；增量同步桥 `sync_sns_realtime_timeline_latest`（2027-2224，
  clean-room 对应 `wce_free_realtime_service.sync_sns_snapshot`，已在 2047 import）；
  full_sync 三端点（1928-1946 → `SNS_FULL_SYNC`）；SSE 订阅 `stream_sns_realtime_events`（1867）；
  `SNS_REALTIME_AUTOSYNC` import（33）。这些与 autosync/full_sync 桥同批，随 P5/P6 配套处理。
- ✅ `routers/chat_contacts.py` 已剥离：source 解析恒映射 decrypted；`_run_contacts_read_with_fallback`
  去掉 realtime→decrypted 回退与 `get_recent_failure` 探测；contacts 收集/profile/群成员三处分流
  realtime 分支移除；AST 整删 8 个 realtime 函数（`_query_realtime_*` 5 个、`_get_contact_profile_realtime`、
  `_collect_contacts_for_account_realtime`，共 464 行）；`_load_enterprise_contact_info` 去 rt_conn 参数
  恒走 sqlite；wcdb_realtime import、未用的 `account_prefers_decrypted_snapshot` import 与
  `_resolve_contacts_source_for_account` 死函数清除。`WCDB_CT_*` 列名候选键（decrypted 段也用）与
  source 枚举 `realtime` 保留。decrypted 用例 34 passed；残留 realtime 专测归 P6。
- ✅ `voice_transcription.py`（位于 `src/wechat_decrypt_tool/`，非 routers/）：`load_voice_data` 删除
  realtime 兜底段（本地未命中返回 b""）；整删 `_list_realtime_voice_server_ids`；
  `list_voice_server_ids` 只扫本地 shard，去掉 policy 判定与 realtime 聚合。编译 0 失败，
  grep wcdb_realtime/WCDB_REALTIME/_wcdb_exec/_list_realtime_voice/account_prefers_decrypted 均 0 匹配。
  ⏳ `sns_full_sync.py`（整组 native→decrypted 桥，见 autosync 段，随 P5/P6 配套处理）。
- autosync：`chat_realtime_autosync.py:27`、`sns_realtime_autosync.py:20`
- ✅ `api.py` 启停链路已摘除：删除 `CHAT_REALTIME_AUTOSYNC` / `SNS_REALTIME_AUTOSYNC` /
  `wcdb_realtime`（`WCDB_REALTIME`, `_wcdb_shutdown`）三行 import；删除 startup 回调里的
  native prime、两桥 `start()`；shutdown 回调只保留 `IMG_HELPER.disable()`，删除两桥 `stop()`、
  `stop_background_prime`、`close_all`、`_wcdb_shutdown` 与锁超时解析。clean-room 引擎在 SSE
  端点按需 `ensure_engine`，无后台桥竞争。编译 0 失败，`import wechat_decrypt_tool.api` 正常。
  ⚠️ 桥模块文件仍被 `chat.py` / `sns.py` / `decrypt.py` / `chat_export_service.py` /
  `sns_full_sync.py` 引用 pause/resume/subscribe/ensure_account/publish，随这些大文件剥离后删桥。

剥离顺序建议：先逐文件确认 decrypted 对照路径齐备（`_open_db_source` 的 SQLite 分支、`_account_has_realtime_source`
判定），再删 realtime 分支；勿在 decrypted 无覆盖时直接删 realtime 调用。

### P4：清理跨模块类型 / 缓存引用（指向将删模块）

- ✅ `wce_free_integrity.py` — `NativeSealedExportResult` 已在本模块内定义等价 frozen dataclass
  （5 字段：`export_id/manifest_size/manifest_sha256/seal_format/envelope`），去掉对
  `native_core_export` 的 lazy import；已加入两处 `__all__`。
- ✅ `export_integrity.py:17-20` — 三元分支改为恒走 `wce_free_integrity.clean_seal_export_manifest`
  （别名 `seal_export_manifest`），else 的 `native_core_export` import 已删；编译 0 失败。
- ✅ `key_store.py` — `_purge_native_raw_key_cache_roots` 函数整删；三处调用点（upsert 陈旧根差集、
  单账号删除、family 删除）连同 `stale_cache_roots`/`source_root`/`removed_roots`/`referenced_roots`
  等仅服务 purge 的局部计算一并清除；`_stored_db_storage_path` 仍被其余逻辑复用，保留。编译 0 失败。
- ✅ `routers/decrypt.py:305-337` — 整段删除 lazy `WCDB_REALTIME.disconnect` 循环与
  `prepare_account_raw_key_cache`（native raw-key cache 预热）块；日志保留。编译 0 失败。
  ⚠️ decrypt guard 的 pause/resume + `_realtime_sync_all_lock` 链路（64-192、471-493、739-768）
  深度嵌入 SSE worker 生命周期，且与 wce_free 引擎并发策略相关，**留 P3 末尾成套处理，本轮未半拆**。

### P5：删除后端 native 封装族 + 精简 platform_support

待删模块（`src/wechat_decrypt_tool/`，行数）：

| 模块 | 行数 |
| --- | --- |
| `native_core_client.py` | 2494 |
| `native_core_realtime.py` | 1370 |
| `native_core_lease.py` | 1231 |
| `wcdb_realtime.py` | 842 |
| `native_core_broker.py` | 626 |
| `native_core_device_credential.py` | 480 |
| `native_core_raw_key_cache.py` | 460 |
| `native_core_telemetry.py` | 396 |
| `native_core_local_runtime.py` | 208 |
| `native_core_database.py` | 225 |
| `native_core_dev_lease.py` | 162 |
| `native_core_export.py` | 70 |

`platform_support.py`（265 行）**部分保留**：

- 保留：`current_platform`、`is_macos`、`is_windows`、`mac_db_key_bundle_dir`、
  `mac_image_scan_helper_path`、`mac_image_scan_library_path`、`runtime_capabilities`、`MAC_DB_KEY_GUIDANCE`
- 待删：`mac_native_core_paths`、`_native_core_resources_ready`，以及 `runtime_capabilities` 里
  `realtime_ready` / `realtime_wcdb` 的 native 判定段。

### P6：测试清理

**本轮已归档**（移至 `tmp/removed_native_tests/`，退出 pytest 收集；git 不可用，暂存可逆，P8 确认无回归后彻底删除）：
上述 19 个专测 + `test_wcdb_decrypted_fallback.py` + `test_sns_full_sync.py`。
`tests/conftest.py` 的 native 收尾 autouse fixture 已摘除：移除 `WECHAT_TOOL_NATIVE_CORE_MODE` /
`ALLOW_DEVELOPMENT_BUILD` 环境变量与 `native_core_broker.stop_native_core_broker` /
`close_native_core_client` / `native_core_dev_lease._cleanup` 收尾；日志抑制 helper 保留。
归档后收集 1513 项无 ImportError；核心 decrypted 套件（wce_free/general/favorites 非 realtime/wrapped/pinning）保持绿色。

待删后端专测文件（`tests/`，本轮归档清单）：

- `test_macos_key_capture_release_audit.py`
- `test_macos_native_core_policy.py`
- `test_native_core_broker_lifecycle.py`
- `test_native_core_dev_lease.py`
- `test_native_core_device_credential.py`
- `test_native_core_export_integration.py`
- `test_native_core_export_verification.py`
- `test_native_core_license_policy.py`（58,964B）
- `test_native_core_local_runtime.py`
- `test_native_core_raw_key_cache.py`
- `test_native_core_realtime.py`（50,649B）
- `test_native_core_telemetry.py`（api.py 埋点中间件已删，当前会失败）
- `test_smoke_native_core_real_database.py`
- `test_wcdb_decrypted_fallback.py`
- `test_wcdb_fallback_frontend.py`
- `test_wcdb_realtime_dll_path_selection.py`
- `test_wcdb_realtime_native_core_required.py`（29,451B）
- `test_wcdb_sidecar_watchdog_desktop.py`
- `test_windows_native_core_policy.py`

- ✅ `conftest.py`：native 收尾 autouse fixture 已摘除——移除 `WECHAT_TOOL_NATIVE_CORE_MODE` /
  `ALLOW_DEVELOPMENT_BUILD` 环境变量与 `native_core_broker.stop_native_core_broker` /
  `close_native_core_client` / `native_core_dev_lease._cleanup` 收尾；日志抑制 helper 保留。
- 业务测试里仍 patch `wcdb_realtime` / `native_core_realtime` / `native_core_client` 的：
  `test_decrypt_stream_sse.py`、`test_favorites.py`、`test_imported_account_isolation.py`、
  `test_contacts_query_fallback.py`、`test_biz_source_auto.py`（前两个 realtime auto 用例）、
  `test_chat_account_avatar_identity.py:12`（改引 `account_identity`）、
  contacts 族：`test_contacts_export.py`（2 个 realtime 用例）、`test_contacts_keyword_pinyin.py`
  （`test_realtime_literal_matches...`）、`test_contact_type_detection.py`（3 个 realtime 用例，
  patch `chat_contacts.WCDB_REALTIME` / `_wcdb_get_avatar_urls`，import 已删后 AttributeError）。
- `test_favorites.py` 6 个 `test_realtime_*` 用例的夹具依赖已删符号：
  顶部 `from ...routers import general as general_router`，setup 用 `general_router._WCDBDatabaseSource(...)`，
  并 patch `wcdb_realtime.native_core_realtime.exec_query`、`native_core_client.parse_native_query_page`。
  P6 需把这些 realtime 夹具改写为 decrypted SQLite 夹具，或随 realtime 分支一并删除；
  其 decrypted 用例当前仍通过（10 passed）。
- 本轮已观察到的 clean-room 断言缺口（P6 改写，非本轮改动引入）：
  - `test_imported_account_isolation.py::test_imported_snapshot_realtime_probe_is_skipped`：
    断言旧 native 分支返回的 `realtime.snapshot_preferred / probe_attempted`；默认 `WCE_FREE=1`
    走 `wce_free_realtime_service.ensure_engine` 分支，返回 `engine.status()`，结构不含这些键 → KeyError。
    P6 按 clean-room 状态结构调整断言，或让 wce_free state 补 `snapshot_preferred` 字段。
  - `test_chat_account_avatar_identity.py` 两个 realtime 用例：`source="realtime"` 被降级 decrypted、夹具无消息库。
- 本轮剥离后新暴露、归 P6 改写的业务测试：
  - `test_favorites_original_message_direction.py`（2 用例）：patch 已删的 `WCDB_REALTIME` /
    `_wcdb_exec_query`，夹具把消息库放在 `db_storage/message/`；回填已改写为遍历 account_dir 明文库。
    需重写为 account_dir 下真 sqlite 夹具（`message_0.db` + `MsgTable` + `Name2Id`），保留 issue #86
    收发方向（isSent）与 join 失败回退 plain select 的语义断言；不要直接删（有回归价值）。
  - `test_sns_page_decrypted_source.py::test_sns_avatar_route_decrypted_source_skips_wcdb_fallback`：
    patch 已删的 `chat_media_router.WCDB_REALTIME`；chat_media 头像兜底已移除，断言改为直接验证
    头像只走 contact.db，或删除该 wcdb 探测断言。同文件其余 patch `sns_router.WCDB_REALTIME` 的用例
    随 sns.py realtime 分支剥离后一并归 P6。
  - `test_decrypt_stream_sse.py::test_db_key_persistence_invalidates_main_and_source_alias_connections`：
    断言已删的 `WCDB_REALTIME.disconnect` 失效逻辑；clean-room 无 native 句柄，该用例删除或改写为
    只断言 key_store 落库成功。
- 本轮回归对账后追加归类（均为测试停留在旧接口/旧断言，非 decrypted 运行时回归）：
  - 导出 HTML 资产名断言：`test_chat_export_html_format.py`、`test_chat_export_html_paging.py`、
    `test_chat_export_chat_history_modal.py`、`test_chat_incremental_export.py` 一批。测试仍找 native
    pyd 按内容哈希生成的 `assets/_wce/c-*.css` / `r-*.js` / `i-*.js`；clean-room
    `wce_free_integrity` 常量已是 `assets/_wce/chat.css` / `chat.js` / `integrity.json`。
    ✅ 已对齐 `test_chat_export_html_format.py` 三处路径断言（360-365、568）与 `wceBrandAttribution`
    归属元素断言（`assertIn` → `assertNotIn`，与 `test_export_integrity:156` 同口径）。
    ⏳ 同文件 `test_html_export_contains_index_and_conversation_page` 仍断言打包 CSS 含
    `.wechat-transfer-card` 样式，但当前 `_load_ui_css_bundle` 产物未携带该类；属前端 CSS 打包/构建
    产物缺口，非 native 剥离问题，需核对前端 css bundle 来源，不在本轮硬改测试。其余 paging/modal/
    incremental 用例的路径前缀断言待 P6 按同一常量名对齐。
  - `test_voice_transcription_manager.py::test_export_with_voice_transcription_holds_model_activity`：
    调 `manager._run_job_safe(job, ..., report_outcome=...)`，旧签名 kwarg 已不存在；P6 对齐当前签名。
  - `test_voice_transcription_manager.py::test_voice_ids_are_collected_from_all_decrypted_media_shards`：
    patch 已删的 `voice_transcription._list_realtime_voice_server_ids`；P6 去掉该 patch。
  - `test_imported_account_isolation.py` 其余 realtime 夹具用例：patch 已删的
    `general_router._open_realtime_db_source` 等；P6 改写为 decrypted 夹具。
  - `test_contacts_query_fallback.py` 7 errors：patch wcdb realtime 连接，整组归 P6 删除/改写。
- 本轮修补的两处前序剥离半断开（真实 decrypted 运行时回归，已修并复验通过）：
  - `chat.py` 三处 `_load_enterprise_contact_info(..., rt_conn=...)`：函数签名已纯 sqlite、无
    `rt_conn` 形参，decrypted 路径走到该调用即 TypeError；已移除三处多余 kwarg
    （4006、4952、7419），`test_chat_image_group_info` decrypted 用例恢复 passed。
  - `chat_helpers._should_keep_session`：企业微信 `@openim` 联系人在个人年报口径
    （`include_official=False`）被误计入守夜人统计；已按口径排除 `endswith("@openim")`，
    官方/联系人口径保留。全部 wrapped 用例 52 passed。
- 环境性失败（非 native 剥离引入，P8 前不处理）：`test_voice_transcription.py` 6 个 faster-whisper
  模型探测用例，本地未安装 faster_whisper；`test_runtime_settings_env_file.py` 2 个用例因 Windows
  临时目录 `PermissionError WinError 32` 占用清理失败；`test_offline_wal_recovery.py` 等若 patch
  wcdb 另归 P6。

### P7：desktop 与配置清理

- ✅ `pyproject.toml` wheel include：三件套 5 条目已删除
  （`wechatdb_client.dll`、`wechatdb_broker.exe`、`libwechatdb_client.dylib`、
  `wechatdb_broker`、`wechatdb_native_build.json`）；TOML 复解析有效。
  69 `VoipEngine.dll`、70 `wce_integrity*.pyd` 属另一批，暂不动。
- desktop 约 40 文件参与打包/签名/引导/冒烟；`desktop/src/main.cjs` 已有 clean-room 分支
  （`WCE_FREE_BACKEND==1` 时复用外部后端、不做 native bootstrap），**保留**。
- ✅ `desktop/package.json`：已删失效的 `!src/wcdb-sidecar.cjs` files 排除项（sidecar 文件不存在）；
  `win.signExts` 移除 `!wechatdb_broker.exe` / `!wechatdb_client.dll` 两条三件套排除，仅保留
  `wce_integrity.pyd` / `img_helper.dll`。JSON 复解析有效。连带需更新 `tests/package-config.test.cjs`
  的 21/102/103 旧断言（P7 成套）。
- ⏳ 三件套在 desktop 的成套引用（160 处，src 运行时 `native-core-runtime.cjs` / `*-bootstrap.cjs` /
  `*-private-pki-runtime.cjs`，scripts 打包/签名/验证/冒烟，tests 夹具，`resources/native-core-source-windows.json`）
  须连同 package.json `beforePack`、签名/PKI 链一起移除，并在可打包环境跑 node 测试验证；不可只删 src 留空装配。
- 待核实删除：native-core 打包清单、私有 PKI / xkey 签名、broker 引导、sidecar watchdog、
  source-runtime-promotion 里三件套装配、相关 `.test.cjs`。
- 前端：前序扫描为 0 残留；如后端删路由，再同步删前端调用与专用 helper、测试断言（参照已完成的 contacts.vue 模式）。

### P8：全量回归

- 对比基线 93 failed / 1617 passed / 23 skipped / 9 errors，确认未新增回归；
  清理 `tmp/scan_native_refs.py`、`tmp/scan_native_refs.txt` 临时扫描脚本。
- **本轮对账（2026-11-14）**：归档前 127 failed / 1583 passed / 23 skipped / 16 errors；
  归档 28 个纯 native 专测 + 清 conftest 钩子后，收集 1453 项无 ImportError，
  84 failed / 1345 passed / 23 skipped / 9 errors / 313 subtests。errors -7 为归档的
  `test_contacts_query_fallback` 组；剩余失败文件全部来自基线名单，无新增 decrypted 回归。
- 剩余 31 失败文件归类：
  - **混测待逐用例拆（P6）**：`test_biz_source_auto`（前 2 条 realtime，第 3 条前端断言保留）、
    `test_chat_account_avatar_identity`（15 用例，含 decrypted/sqlite 夹具与 `resolve_account_native_wxid`
    工具用例须保留，import 改 `account_identity`）、`test_chat_message_calendar_heatmap`、
    `test_chat_source_auto`、`test_contact_type_detection`、`test_contacts_export`、
    `test_contacts_keyword_pinyin`、`test_favorites`（6 个 realtime 子用例）、`test_imported_account_isolation`、
    `test_sns_page_decrypted_source`、`test_chat_image_group_info`（realtime 子用例）、
    `test_favorites_original_message_direction`（重写 sqlite 夹具，勿删）。
  - **前端静态断言过期（非 native）**：`test_chat_realtime_scope_frontend`、
    `test_chat_switch_performance_frontend`、`test_guidance_dialog_frontend`。
  - **导出格式断言/产物缺口**：`test_chat_export_html_format`、`html_paging`、`chat_history_modal`、
    `chat_incremental_export`、`test_export_excel_format`（按 clean-room 常量名对齐；`.wechat-transfer-card`
    CSS 产物缺口另核前端 bundle）。
  - **旧签名/旧 helper**：`test_voice_transcription_manager`（`report_outcome` kwarg、
    `_list_realtime_voice_server_ids`）。
  - **环境性/macOS 本地抓取路径（Windows 环境跑，非剥离回归）**：`test_voice_transcription`、
    `test_runtime_settings_env_file`、`test_key_service_*`、`test_macos_*` 一组。

## 6. 风险与硬约束

- **删被测试 patch 的 import 会导致 `AttributeError`**：删模块前必须先核实同模块测试里
  `patch.object` / `patch` 的目标符号；测试 patch 依赖的符号要么随测试一起删，要么先把 patch 目标改掉。
- native_core 封装族被测试与 desktop 链路深度绑定，不能仅凭「引用了 `wce_*` 名字」就删；
  删除前逐个核实可达性与测试依赖。
- 每条 realtime 分支删除前，先确认 decrypted / wce_free 明文库路径有等价覆盖。
- 待删模块内仍被其他保留模块引用的符号（P4 四类）须先解引用，再删模块。

## 7. 参考锚点

- 上游 issue 正文：`https://github.com/LifeArchiveProject/WeChatDataAnalysis/issues/139`
- #109 files：`https://github.com/LifeArchiveProject/WeChatDataAnalysis/pull/109/files`（版本号 PR，与私有化无关）
- #104 retired ASR：`https://github.com/LifeArchiveProject/WeChatDataAnalysis/pull/104/files`
- 本地私有组件对照：`docs/project-native-interface-research.md`（§3 49-64 行、§4 68-90 行）
- clean-room 替代对照：`docs/WeChatDataAnalysis-逆向调查与本地实现总报告.md`（57-59、131-137、243 行附近）
- 引用矩阵：`tmp/scan_native_refs.txt`（重新生成：`.venv\Scripts\python.exe tmp\scan_native_refs.py`）
