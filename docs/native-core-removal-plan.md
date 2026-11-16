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

> 现状：P3–P8 各阶段均已闭环，最终状态见文末「阶段状态交接」；本节保留为逐阶段进度时间线，
> 各 round 段内的"剩余阻塞/待删"为当时快照，不代表当前待办。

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
  （现状：sns.py 旧 native realtime 分支已在 #42 剥离，autosync/full_sync 桥已归档，保留的是
  活跃 free 实时链 `wce_free_realtime_service` 与 `/api/sns/realtime/*`。）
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
  （现状：`sns_full_sync.py` 与两个 autosync 桥已归档至 `tmp/removed_native_modules/`。）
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

| 模块 | 行数 / 状态 |
| --- | --- |
| `native_core_client.py` | 2494 ✅ round12 归档 `tmp/removed_native_modules/` |
| `native_core_realtime.py` | 1370 ✅ round12 归档 |
| `native_core_lease.py` | 1231 ✅ round12 归档 |
| `wcdb_realtime.py` | 842 ✅ round12 改造为纯占位薄壳（旧实现 `wcdb_realtime.native.py.bak` 归档） |
| `native_core_broker.py` | 626 ✅ round12 归档 |
| `native_core_device_credential.py` | 480 ✅ round12 归档 |
| `native_core_raw_key_cache.py` | 460 ✅ round12 归档 |
| `native_core_telemetry.py` | 396 ✅ round12 归档 |
| `native_core_local_runtime.py` | 208 ✅ round12 归档 |
| `native_core_database.py` | 225 | ✅ round10 已归档 `tmp/removed_native_modules/` |
| `native_core_dev_lease.py` | 162 ✅ round12 归档 |
| `native_core_export.py` | 70 | ✅ round10 已归档 `tmp/removed_native_modules/` |

`platform_support.py`（265 行）**部分保留**：

- 保留：`current_platform`、`is_macos`、`is_windows`、`mac_db_key_bundle_dir`、
  `mac_image_scan_helper_path`、`mac_image_scan_library_path`、`runtime_capabilities`、`MAC_DB_KEY_GUIDANCE`
- ✅ round11 已删：`mac_native_core_paths`、`_native_core_resources_ready`，以及
  `runtime_capabilities` 里 `realtime_ready` native 判定段；`realtime_wcdb` 收口
  `system == "windows"`（macos False），`realtime_wcdb_note` 改为 clean-room 快照提示。
  前端不读该字段，`__all__` 同步移除 `mac_native_core_paths`。

### P6：测试清理

**本轮已归档**（移至 `tmp/removed_native_tests/`，退出 pytest 收集；目录被 `.gitignore` 整体忽略，作为可逆回退保留，未做物理彻底删除）：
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
    `.wechat-transfer-card` 样式。（现状：该类已由 `resources/chat.css` 携带，用例随后端全量回归
    通过；其余 paging/modal/incremental 路径前缀断言亦已按同一常量名对齐。）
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
  （现状：该链已成套裁除并归档至 `tmp/removed_desktop/`，desktop 测试 80/80，见文末交接段。）
- 待核实删除：native-core 打包清单、私有 PKI / xkey 签名、broker 引导、sidecar watchdog、
  source-runtime-promotion 里三件套装配、相关 `.test.cjs`。（现状：同上，已归档清退。）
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

- **本轮对账（2026-11-15，round3）**：后端 `31 failed / 1365 passed / 23 skipped / 9 errors /
  315 subtests`，与 round2 逐项一致；失败文件全部落在上面的环境性/平台性名单，无新增 decrypted
  回归。前端 `node --test` 68 passed、`vitest` 56 passed。后端入口 `import wechat_decrypt_tool.api`
  正常，UI 从 `frontend/.output/public` 提供。pytest 收集 1426 项无 ImportError。
  - 本轮修复的产物缺口：导出 CSS bundle 未携带卡片类（`resources/chat.css` 由前端 chat.css 复制，
    `wce_free_integrity.export_css` chat 分支读该资源）；integrity 侧卡空 bundle 回退
    （`_seal_bundle_payload`）；folder 模式 clean-room `folder_runtime_js()`；片段 HTML JSON
    安全内嵌；增量快照 boundary 兜底；zip `manifest.json`/`signature.wes` 重复写入警告消除
    （`_write_native_zip_sidecars` 同名跳过）。
  - 已清理：`tmp/scan_native_refs.*`、早期 failed 清单、nuxt 日志、测试夹具残留目录；纯 native
    专测、旧后端模块与桌面旧脚本分别归档于 `tmp/removed_native_tests/`、
    `tmp/removed_native_modules/`、`tmp/removed_desktop/`（整目录被 `.gitignore` 忽略，作为可逆
    回退保留，不进版本库与打包，未做物理彻底删除）；`tmp/` 另含各轮 `.bak` 备份、全量对账基线
    文本与扫描/冒烟脚本。
  - desktop `package-config.test.cjs` 两条过期三件套排除断言已对齐现状（sidecar 源文件不存在、
    win signExts 仅留 `wce_integrity.pyd`/`img_helper.dll`）；余 2 条（`.github/workflows`
    CI 文件缺失、macOS native image-key 内存扫描冒烟链）随 P7 成套处理。

- **本轮对账（2026-11-15，round6）**：后端 `31 failed / 1357 passed / 23 skipped / 9 errors /
  315 subtests`；失败/ERROR 名单与 round3 基线逐项一致（`Compare-Object` 零差异），无新增
  decrypted 回归。passed 减少全部对应本轮归档删除的 realtime 专测用例。前端 `node --test`
  68 passed、`vitest` 56 passed；`import wechat_decrypt_tool.api` 正常；pytest 收集 1424 项
  无 ImportError。
  - chat.py P3 本轮已剥（decrypted 对照路径齐备的低风险块与辅助端点）：
    群昵称 wcdb 辅助整删；5 处消息/会话/联系人列表展示名+头像 wcdb 补充块收口 contact.db +
    本地头像；账号自身展示名 wcdb 连接单查（`_from_connection`/get_connection/ensure_connected）
    整删，收口 `_read_account_profile_display_name` + contact.db 回退；import 块移除
    `get_group_members`/`get_group_nicknames`/`get_avatar_urls`/`get_contact`/`get_display_names`；
    `_is_chat_realtime_available` 恒 False；`_chat_source_fallback_meta` 去
    `get_recent_failure`（retry_after 恒 0）；日历端点 realtime 计数分支剥除（decrypted 分库
    聚合提为顺行）；anchor 端点 realtime 分支剥除；清理已无调用的
    `_fetch_realtime_message_anchor_via_exec` 死函数与 `fetch_daily_counts_via_exec`/
    `fetch_anchor_via_exec` reader import。
  - 配套测试：删 2 条纯 native 连接用例与未用的 `_RealtimeConnection`/`threading`；decrypted
    用例与公共装配移除对已删符号的 patch；`test_chat_calendar_queries.py` 归档 5 条 realtime
    专测（跨分片边界/失败分片/缺库错误/大月基准 reader 探针），保留 5 条 decrypted 整数/文本
    时间戳与分片错误用例。
  - chat.py 剩余 realtime 触点归 **#21** 成套处理：消息列表/搜索/会话主查询读取辅助
    （`get_messages`/`get_sessions`/`exec_query`/游标 `open/fetch/close`/rows reader）、
    realtime 状态探测端点与 SSE、增量同步桥（`sync_chat_realtime_messages[_all]`）、self-heal
    补表同步、`disconnect` 清理。默认 `WCE_FREE_BACKEND=1` 下
    `_resolve_chat_source_for_account` 恒返回 `decrypted`，这些分支不可达；剥除前须逐端点
    核验 decrypted 返回字段完整，并同步前端 realtime 模式契约。`_wcdb_resolve_account_native_wxid`
    （account_identity 别名）为 clean-room 工具，保留。

- **本轮对账（2026-11-15，round7）**：后端 `31 failed / 1352 passed / 23 skipped / 9 errors /
  315 subtests`；31 failed 名单与 round6 逐项一致（`Compare-Object` 零差异），9 errors 为同批
  macOS 环境性项（fcntl/LLDB）。passed -5 对应归档 `test_chat_realtime_change_scan.py` 4 条 +
  删除 1 条 realtime native_wxid 夹具用例，无新增 decrypted 回归。
  - chat.py 本轮续剥（编译/导入通过，chat decrypted 批次绿色）：旧 `/api/chat/realtime/stream`
    db_storage mtime 轮询 SSE 端点与 `_scan_db_storage_mtime_ns` 整删（前端仅订阅 clean-room
    `/realtime/messages` 与 `/realtime/status`）；状态探测 worker/常量整删，`/realtime/status` 收口
    clean-room ensure_engine 早返回 + decrypted 兜底；账号上下文去 `WCDB_REALTIME.get_status`；删账号
    disconnect 块；账号列表移除 `SNS_REALTIME_AUTOSYNC.ensure_account` 启动块并摘 import；
    `_connect_realtime_for_chat_source` 收口恒 decrypted；会话列表 realtime ensure/get_sessions/normalize
    块整删保留 SessionTable 路径，企业群查询收口 contact.db 直连。
  - 归档测试：`tmp/removed_native_tests/test_chat_realtime_change_scan.py`；身份测试删 1 条
    realtime native_wxid 夹具用例。
  - chat.py 仍保留的不可达 realtime 触点（归 #21）：消息列表/搜索主查询 exec/cursor/get_messages
    读取块、同步桥 `sync_chat_realtime_messages[_all]` 与其 Name2Id/会话 live 同步辅助、self-heal
    补表同步、`_fetch_realtime_message_rows[_via_exec/_via_cursor/_context]` reader 封装、群昵称辅助
    rt_conn 形参。

- **本轮对账（2026-11-15，round8）**：后端 `31 failed / 1349 passed / 23 skipped / 9 errors /
  315 subtests`；31 failed 名单与 round7 `Compare-Object` 零差异，9 errors 同批 macOS 环境性项。
  passed -3 对应归档纯旧 autosync 用例 `test_sns_realtime_events.py` 3 条，无新增 decrypted 回归。
  - decrypt.py：摘除 `CHAT_REALTIME_AUTOSYNC` import；`_acquire_decrypt_account_guards` 恒返回空守卫、
    `_release_decrypt_account_guards` 空实现，`_get_realtime_sync_all_lock` 整删（clean-room 无并发
    realtime 写线程，解密守卫空转）。函数签名保留以兼容既有 SSE/POST 调用链与测试 mock。
  - chat_export_service.py：摘除 `CHAT_REALTIME_AUTOSYNC` import；导出前 pause_account / finally
    resume_account 块整删，`realtime_paused`/`realtime_pause_reason` 变量移除。
  - sns.py：full_sync 三端点（start/status/cancel）收口恒返回 `_build_clean_full_sync_job`，删除
    `SNS_FULL_SYNC` start/get/cancel 旧调用；`/api/sns/realtime/events` SSE 改用 clean-room
    `ensure_engine + iter_events`（复用实时引擎事件流），移除 `SNS_REALTIME_AUTOSYNC`
    subscribe/unsubscribe 与 `_format_sns_sse_event`；摘两条桥模块 import。
  - 归档测试：`tmp/removed_native_tests/test_sns_realtime_events.py`（3 条，绑定旧 autosync
    subscribe/unsubscribe/queue 容量，clean-room 下无对应实现）。
  - **未剥（成套阻塞，归 #21/#22）**：sns.py 时间线双源 realtime 分支（`ensure_connected`/
    `get_sns_timeline`/`exec_query`/`get_recent_failure`/`WCDBRealtimeError`，2617-3168）与
    sync_latest 旧 WCDB 增量段（2055-2411）；chat.py 主查询/搜索/同步桥旧段；chat_export_service
    wcdb 读取触点。这些分支被一批测试通过 `patch.object(sns_router.WCDB_REALTIME, ...)` /
    `_wcdb_*` 别名绑定（`test_sns_page_decrypted_source`、`test_chat_export_targets`、
    `test_chat_realtime_name2id_sync`、`test_chat_calendar_queries`、`test_imported_account_isolation`、
    `test_record_export`、`test_favorites` 等），后端分支与夹具必须成套改写/归档后才能移除顶层
    wcdb_realtime import，否则 patch 不存在属性会 AttributeError。`_wcdb_get_display_names`
    后端已无调用但测试仍 patch，暂保留别名。

- **本轮对账（2026-11-15，round9）**：后端 `31 failed / 1349 passed / 23 skipped / 9 errors /
  315 subtests`，与 round8 名单逐项一致，无新增 decrypted 回归；`import wechat_decrypt_tool.api`
  正常，pytest 收集 1410 项。
  - 归档三桥模块至 `tmp/removed_native_modules/`：`chat_realtime_autosync.py`、
    `sns_realtime_autosync.py`、`sns_full_sync.py`。核实：三者无 `APIRouter`、未被
    `api.py` `include_router`、tests 无 `import`（仅前端事件名/helper 字符串断言）、
    保留 routers/export 对其符号的引用在前序 round7/8 已清空。删除后 api 导入、收集正常。
  - 三桥内部曾互链：`sns_full_sync` → `sns_realtime_autosync.SNS_REALTIME_AUTOSYNC`、
    `sns_full_sync` → `wcdb_realtime`；随整组归档解除。

- **本轮对账（2026-11-15，round10）**：后端 `31 failed / 1349 passed / 23 skipped / 9 errors /
  315 subtests`，与 round9 `Compare-Object` 零差异；api 导入、收集 1410 正常。
  - 归档两个 native 叶子模块至 `tmp/removed_native_modules/`：`native_core_export.py`(70)、
    `native_core_database.py`(225)。核实：保留 src 运行代码与 tests 均无 `import`（仅
    `wce_free_backend.py` 注释/文档字符串提及）；整簇内其余模块不反向 import 二者；
    `open_native_core_database_source` 无外部调用点，`wce_free_backend` 替身 `WceFreeRow`
    为独立纯 Python 实现。`tools/smoke_native_core_real_database.py` 独立冒烟脚本引用
    `native_core_export`，非运行链路，未随 src 加载。
  - 清理 `test_offline_wal_recovery.py::test_partial_output_still_saves_cross_database_authenticated_key`
    的冗余 realtime 绑定：删 `import wcdb_realtime as realtime` 与
    `monkeypatch.setattr(realtime.WCDB_REALTIME, 'disconnect', ...)`。后端 `_persist_db_keys`
    已无 disconnect/WCDB 调用，该 patch 为前序遗留防御；文件 25 passed。
  - **剩余 native 强耦合簇（整簇互链，须成套删除）**：`native_core_client`、
    `native_core_realtime`、`native_core_lease`、`wcdb_realtime`、`native_core_broker`、
    `native_core_device_credential`、`native_core_raw_key_cache`、`native_core_telemetry`、
    `native_core_local_runtime`、`native_core_dev_lease`。唯一对外暴露路径是 `wcdb_realtime`，
    仍被 `routers/chat.py:98`、`routers/sns.py:34`、`chat_export_service.py:96` 顶层 import；
    未解引用这三处前，整簇任一模块都不能归档（簇内强环）。
  - **解引用前置测试清单（#22 成套）**：`test_sns_page_decrypted_source`、
    `test_chat_export_targets`、`test_chat_realtime_name2id_sync`、`test_chat_calendar_queries`、
    `test_imported_account_isolation`、`test_record_export`、`test_favorites`、
    `test_chat_account_avatar_identity`、`test_chat_search_index_targets`、
    `test_chat_message_calendar_heatmap`、`test_offline_wal_recovery`(已清一处) 等仍 patch
    `WCDB_REALTIME` / `_wcdb_*` 顶层别名；后端旧段与夹具须成套改写/归档后才能移除顶层
    wcdb_realtime import。

- **本轮对账（2026-11-15，round11）**：后端 `31 failed / 1348 passed / 23 skipped / 9 errors /
  315 subtests`，31 failed 名单与 round10 逐项一致；passed -1 对应删除的 1 条 native-core
  资源校验专测，无新增 decrypted 回归。api 导入正常，platform_support 测试 23 passed。
  - ✅ `platform_support.py` 精简：删 `mac_native_core_paths`、`_native_core_resources_ready`
    两函数与 `import json`；`runtime_capabilities` 去掉 `native_core_paths`/`realtime_ready`
    计算；`realtime_wcdb` 收口 `system == "windows"`，`realtime_wcdb_note` 改为 clean-room
    快照提示；`__all__` 同步移除符号。后端仅 keys.py 读 `macos_lldb_fallback`、system.py
    透传 capabilities，无代码读取 `realtime_wcdb`；前端也不消费该字段。
  - 配套测试：`test_macos_platform_support.py` 删除
    `test_macos_realtime_capability_rejects_an_incomplete_native_core`（整组测 native core
    资源清单校验）；`test_apple_silicon_capabilities...` 去掉 `mac_native_core_paths` patch
    与 fixture，`realtime_wcdb` 断言改为 macos False；删未再用的 `import json`。

- **本轮对账（2026-11-15，round12）**：后端 `31 failed / 1348 passed / 23 skipped / 9 errors /
  315 subtests`，31 failed 名单与 round11 `Compare-Object` 零差异，9 errors 同批 macOS
  环境性项；`import wechat_decrypt_tool.api` 正常，pytest 收集 1409 项无 ImportError。
  - ✅ **整簇归档**：`wcdb_realtime.py` 由 842 行 native 实现改造为纯占位薄壳（保留旧调用方与
    测试引用的异常类 `WCDBRealtimeError`、占位管理器 `WCDBRealtimeManager`/`WCDB_REALTIME`、
    全部 wrapper 函数签名；`ensure_connected` 返回 None，读取类 wrapper 抛 `WCDBRealtimeError`
    或返回空集合，不加载任何 native 组件）。9 个强耦合簇模块整组移至
    `tmp/removed_native_modules/`：`native_core_client`、`native_core_realtime`、
    `native_core_lease`、`native_core_broker`、`native_core_device_credential`、
    `native_core_raw_key_cache`、`native_core_telemetry`、`native_core_local_runtime`、
    `native_core_dev_lease`；旧 `wcdb_realtime.native.py.bak` 一并留存可逆回退。
  - 归档 tools 下两个引用簇的独立冒烟脚本：`smoke_native_core_real_database.py`、
    `smoke_native_core_local_runtime.py`（非 pytest 收集、非运行链路）。
  - 测试适配：`test_chat_account_avatar_identity.py` 的 `resolve_account_native_wxid` 引用源
    由 `wcdb_realtime` 改为正式实现所在的 `account_identity`；顺带修正
    `account_identity.normalize_native_account_name` 的 wxid_ 前缀剥离口径——`wxid_dead` 这类
    普通 wxid 不再被通用 4-hex 后缀正则误剥，仅当 wxid_ 后仍有独立分段再跟后缀才剥离。
  - **现状**：src 运行链路已不加载/不实例化任何 native 族；三处保留模块
    （`routers/chat.py:98`、`routers/sns.py:34`、`chat_export_service.py:96`）仍顶层
    `from .wcdb_realtime import ...`，但导入的是薄壳符号；旧 realtime 分支在
    `WCE_FREE_BACKEND=1` 下恒不可达。旧分支物理删除与顶层 import 解引用归入 #20/#21 收尾。
  - **round13 复核**：后端 `31 failed / 1348 passed / 23 skipped / 9 errors / 315 subtests`，
    与 round12 失败/错误名单 `Compare-Object` 零差异；三处保留模块独立导入 `routers.chat`、
    `routers.sns`、`chat_export_service` 均无 ImportError；`compileall` 通过、`api` 导入正常、
    收集 1409 项；前端产物 `frontend/.output/public/index.html` 就位。31 failed + 9 errors 全部
    为环境性/平台性项（faster-whisper 未装、key_service DLL、macos fcntl/LLDB/私有 PKI 夹具、
    WinError 32 占用、`.github/workflows` 缺失），非剥离回归，P8 前不在本机处理。

  - **round14 复核**：后端 `1369 passed / 40 skipped / 0 failed / 0 errors / 317 subtests`，
    对照 round13 `31 failed / 1348 passed / 23 skipped / 9 errors / 315 subtests`；失败与错误
    全部清零，passed +21、skipped +17（平台守卫纳入 skip）。本轮分类处置：
    1. `test_runtime_settings_env_file.py` 2 条：临时目录退出后 cleanup 才恢复 cwd，Windows
       不允许删除当前工作目录；改为 `finally` 中退出 `TemporaryDirectory` 前先 `chdir(prev)`。
    2. faster-whisper 可选依赖未装 6 条：补装 `faster-whisper 1.2.1` + `ctranslate2 4.9.0`；
       降级文案断言对齐当前实现，复跑 44 passed。
    3. `test_key_service_*` 4 条：旧测试假设 auto 失败自动回退侵入式 Hook，属过期契约；当前
       安全策略为 auto 仅走 v4 内存扫描、失败不回退 Hook，Hook 须经独立端点手动确认。hook 用例
       补 `manual_hook_confirmed=True`，auto 回退用例改写为「v4 失败不触碰 Hook」。
    4. macOS 命令行/状态路径跨平台序列化：产品侧 `str(Path)` 在 Windows 产出反斜杠，与 POSIX
       命令参数/状态比较不等；命令行路径改用 `.as_posix()`（`macos_native_capture.py` 三处、
       `macos_inplace_capture.py` 状态比较、`macos_db_key_capture.py` 签名命令）。
    5. 平台专属用例按既有先例加 `skipUnless(darwin)`：POSIX 0o600 权限位断言（Windows chmod
       不保留组/其他位）、`/usr/bin/ditto`+`/usr/bin/unzip` 备份、fcntl 文件锁、LLDB prepare
       编排；非权限位的内容断言仍跨平台保留。
    6. `test_macos_manual_launch.py` 9 个 setup ERROR：`prepared` fixture 走 macOS prepare/confirm
       编排，Windows 被平台守卫拦截并连带触发 `platform.system()` 的 `ver` 子进程探测；fixture
       顶部统一 `pytest.skip`，其余 4 个 UI 用例照常运行。
    7. `test_chat_incremental_export.py` 2 个 privacy subtests：`with sqlite3.connect(...)` 上下文
       只提交不关闭连接，teardown 删 `message_0.db` 被占用（WinError 32）；改为显式
       `connect/commit/finally close`。
    - decrypted 冒烟（`tmp/smoke_decrypted.py`，`WCE_FREE_BACKEND=1`/`WCE_FREE_DECRYPT=1`）：
      sessions 200 / messages 200 / sns timeline 200，source 均 `decrypted`。
    - 剩余 P3/P7 成套阻塞关系不变（见下节）：三文件旧 realtime 死代码仍由薄壳兜底、clean-room
      不可达；物理删除须与仍 patch `WCDB_REALTIME`/`_wcdb_*` 的测试夹具成套改造。

  - **round15 复核（desktop 打包去签名/PKI/native-core 重构 + 后端回归）**：
    - **desktop 打包链路（P7 落地）**：按用户要求「desktop 打包不用签名，走普通 PyInstaller
      那种方式」，剥离旧 native-core 装配 / 私有 PKI 证书签名 / 旧 installer / 成套
      smoke/promotion/verifier 链。后端本就已是 PyInstaller onefile（`uv run pyinstaller`，
      产物 `wechat-backend.exe`/`wechat-backend`），保留该链；叠在其上的 native-core 包袱移除。
      - `desktop/scripts/build-backend.cjs` 重写：删 native-core 清单 schema 校验/artifact
        解析/暂存、macOS xkey 打包、integrity cargo 编译、`runIntegrityPreflight`、darwin
        image-scan/db-key helper 强制校验；保留 `prepareRuntimeNativeDir`（拷贝 src/native
        运行时资源，过滤 `__pycache__`/.pyc、macos/db-key、broker/client/legacy wcdb 名集）、
        `validateRuntimeNativeHelpers`（仅校验 weflow_wasm 4 文件）、opencc/watchfiles 冒烟、
        win version-file + hidden-import `key_v4`/`yara`、GPU torch/transformers 分支与非 GPU
        exclude、qwen stdlib 发现、runtimeNativeDir 拷到 `distDir/native`、清 stale pyproject.toml。
      - `desktop/src/main.cjs`：删两 PKI 模块 require、`configurePrivatePkiUpdateVerification`
        整段调用、`main()` 开头 win32 `resolvePrivatePkiRuntime` 与 darwin
        `ensureMacosPrivatePkiTrust` 两段引导块；保留 `clearNativeCoreRawKeyCache()`（仅清本地
        残留目录 `.native-core-cache-v1`，不加载 native 组件）。当时保留的 updater 骨架（缺
        `app-update.yml` 自动禁用、`checkForUpdatesInternal` 手动下载兜底）已于 round24 #56–#60
        成套裁除。
      - `desktop/package.json`：删 `beforePack`/`afterPack`/`afterSign`、`resources/signing`
        extraResources、win `forceCodeSigning`/`signExts`/`signtoolOptions`、mac
        `hardenedRuntime`/`gatekeeperAssess`/`entitlements`/`entitlementsInherit`/`sign`、
        `publish`；`electronFuses` 仅留 `runAsNode: true`；extraResources 保留 ui/backend/ffmpeg；
        nsis 保留 `oneClick:false`/`allowToChangeInstallationDirectory`/`installer-custom.nsh`。
        scripts 删 verify:mac:native/verify:mac:distribution/smoke:mac/smoke:mac:image-scan/
        smoke:win/smoke:win:real 与 `dist:mac:arm64:release`；devDependencies 删 `@electron/osx-sign`。
        本轮再清未用 `electron-winstaller`（旧 Squirrel 打包器，无代码 require）；直接引用的
        `pngjs` 显式补入 devDependencies。
      - 归档（可逆目录 `tmp/removed_desktop/`，分 scripts/src/tests/resources）：26 个旧
        打包/签名/PKI/smoke/verifier/promotion 脚本；6 个 PKI/native-core 运行时 src 模块；
        18 个绑定旧链测试 + `pe-export-fixture.cjs`；resources 内
        `native-core-source-macos.json`/`native-core-source-windows.json`/
        `entitlements.mac.plist`/`signing` 目录。`installer-custom.nsh` 经核查纯安装/输出目录/
        卸载清理逻辑（无 PKI/native-core），连同 `installer-output-dir.ps1`/
        `installer-install-dir.ps1` 保留。
      - desktop 测试：`package-config.test.cjs` 重写为仅通用配置断言；保留 11 个测试文件，
        `node --test tests/*.test.cjs` **80 tests / 80 pass / 0 fail**。
    - **后端回归**：round15b `1368 passed / 40 skipped / 1 failed / 317 subtests`；唯一失败
      `test_sns_performance_optimizations.py::test_sns_user_stats_cache_reuses_unchanged_database_version`
      为 Windows WinError 32 临时库句柄占用清理问题，单跑 4 passed，属环境性 flaky，非剥离回归。
      round16 复核全量 `1369 passed / 40 skipped / 0 failed / 0 errors / 317 subtests`，
      flaky 不复现，与 round14 基线持平，无新增 decrypted 回归。
      - 对齐过期契约断言：`test_voice_transcription_contract.py` 删除已废弃的
        `buildIntegrityNativeBinary()` / `runIntegrityPreflight(...)` 两条打包断言（integrity
        cargo 编译/preflight 已随 build-backend 重写移除）；该类 6 passed。
    - **P3 复核结论（#20/#21）**：`routers/chat.py`、`routers/sns.py`、`chat_export_service.py`
      三处顶层 `from .wcdb_realtime import ...` 仍导入薄壳符号；逐触点核实旧 WCDB 分支均由
      `WCE_FREE_BACKEND == "1"` 提前 return（sync/sync_all/sync_latest 走
      `wce_free_realtime_service.sync_chat_snapshot`/`sync_sns_snapshot`）或
      `source_norm == "realtime"` 守卫隔离，clean-room 默认不可达，薄壳 `ensure_connected`
      返回 None 兜底。物理删除旧分支与顶层 import 仍被 13 个测试文件通过
      `patch.object(WCDB_REALTIME, ...)` / `_wcdb_*` 别名绑定（清单见 round10 段），须成套
      改写/归档后才能移除，否则 patch 不存在属性触发 AttributeError。本轮按「能正常跑」硬约束
      保留薄壳兜底，不做半拆；decrypted/wce_free 明文库路径覆盖完整，free 链路功能正常。

    - **round17 复核（可安全删除项二次清理）**：后端全量 `1361 passed / 40 skipped /
      0 failed / 0 errors / 317 subtests`（对照 round16 `1369 passed`，passed -8 对应归档/
      裁剪的 8 条纯 realtime 用例，无新增 decrypted 回归）；desktop `node --test tests/*.test.cjs`
      **80/80 pass**；decrypted 冒烟（`WCE_FREE_BACKEND=1`/`WCE_FREE_DECRYPT=1`）sessions
      20、messages 10、sns 10，source 均 `decrypted`。本轮安全清理：
      1. 归档纯 realtime 专测 `tmp/removed_native_tests/test_chat_realtime_name2id_sync.py`
         （2 条，绑定 `_sync_output_name2id_from_live` / `_sync_chat_realtime_messages_for_table`
         的旧 realtime 同步函数）。
      2. 裁剪 `test_chat_export_targets.py`：移除 6 个 `test_realtime_*` 用例与
         `_DummyRealtimeConn` 连接夹具、未用的 `threading`/`patch` 导入；保留 3 个
         decrypted 目标解析/计数用例（contact/session/message sqlite 夹具不变）。
      3. `routers/sns.py` 删后端零调用死别名 `get_display_names as _wcdb_get_display_names`；
         同步删 `test_sns_page_decrypted_source.py` 中对该别名的 `patch.object` 与
         `assert_not_called` 断言（decrypted self_info 守卫逻辑不变）。薄壳
         `get_display_names` wrapper 仍被 `chat_export_service` realtime 分支引用，保留。
      4. `routers/favorites.py::list_favorites` 的 `source` 默认值由 `realtime` 收口为
         `decrypted`（`_open_db_source` 本就只打开 decrypted SQLite，realtime 名存实亡；
         前端收藏接口不传 source）；`test_favorites.py` 默认源断言同步改为 `decrypted`。
      5. 薄壳 `wcdb_realtime.py` 移除 5 个全仓零引用占位 wrapper：`close_account`、
         `get_avatar_urls`、`get_contacts_compact`、`get_group_members`、`get_group_nicknames`
         及对应 `__all__` 条目；保留三文件仍 import 的 wrapper 与异常类/管理器。
      6. 归档旧 native 构建/审计 tools 脚本至 `tmp/removed_native_modules/tools/`：
         `rebuild_wcdb_release.py`（旧私有 WCDB native 签名组件下载/45 天有效期构建）、
         `audit_macos_key_capture_release.py`（旧 macOS 抓取 release 审计）；二者无 src/CI/
         desktop 打包引用，仅旧文档提及。保留 `qwen_runtime_stdlib.py`（build-backend 调用）、
         `generate_qwen_gpu_manifest.py`（qwen GPU 清单开发工具）；`publish-desktop-release.py`
         原列于此，已于 round24 #59 归档至 `tmp/removed_native_modules/tools/`（付费发布链路）。
      - **round18 复核（薄壳二次瘦身 + 死 import 收口）**：后端全量 `1361 passed / 40
      skipped / 0 failed / 0 errors / 317 subtests`；desktop `node --test tests/*.test.cjs`
      **80/80 pass**；前端 `node --test tests/*.test.mjs` **68/68 pass**、`vitest run`
      **56/56 passed**；decrypted 冒烟 sessions 20、messages 10、sns 10，source 均
      `decrypted`。本轮安全清理：
      1. 薄壳 `wcdb_realtime.py` 第二批删 4 个全仓零引用占位 wrapper：`open_account`、
         `get_contact`、`decrypt_sns_image`、`shutdown`；删未用的 `TypeVar`/`_T` 与未用的
         `logger`/`get_logger` 导入；`__all__` 同步移除对应条目。
      2. 管理器删 4 个零引用方法：`invalidate_runtime`、`close_all`、
         `start_background_prime`、`stop_background_prime`；保留测试 patch 仍绑定的
         `get_recent_failure`/`get_connection`/`is_connected`/`get_status`/
         `ensure_connected`/`disconnect` 与仍被三文件 import 的 wrapper。
      3. 死 import 收口：`favorites.py` 删未用 `Path`；`routers/chat.py` 删未用
         `StreamingResponse`；`asr_worker.py` 函数内 try 块删未用的
         `transformers` `AutoProcessor`/`AutoModelForMultimodalLM`（GPU 模型由
         `QwenGpuBackend` 自加载，`torch` 检查保留）。
      4. 打包链核对：`build-backend.cjs` 引用的 `weflow_wasm` 4 个运行时资源、
         `resources/{sns.css,voice_models.json,qwen_gpu_runtime.json}`、
         `tools/qwen_runtime_stdlib.py` 均就位；`installer-custom.nsh` 仅处理安装/输出
         目录，无签名/PKI 残留；当时 `isAutoUpdateEnabled` 在缺 `app-update.yml` 时禁用，
         不触达更新包签名校验（该开关已于 round24 #56–#60 裁除）。
      - **round19 复核（前端/导出标签收口 + 独立 native 回退块删除 + 命名债）**：后端全量
        `1360 passed / 40 skipped / 0 failed / 0 errors / 317 subtests`；desktop
        `node --test tests/*.test.cjs` **80/80 pass**；前端 `node --test tests/*.test.mjs`
        **68/68 pass**、`vitest run` **56/56 passed（10 文件）**。本轮安全清理：
        1. 前端请求侧 realtime 标签收口：`useApi.js` `buildGeneralUrl` 不再把 source
           默认写死 `'realtime'`（改为仅在调用方显式传入时设置，后端默认 auto→decrypted）；
           `listFavorites` 去掉硬编码 `query.set('source','realtime')`，同改为可选传 source；
           `useChatMessages.js` 好友验证请求去掉 `source:'realtime'`。同步改写
           `test_favorites_frontend.py`（断言可选 source、不含硬编码 realtime）与
           `test_contact_profile_verification_frontend.py`（断言不含 `source:'realtime'`）。
           `stores/chatRealtime.js` 的 `preferredSource/activeSource` 是后端快照偏好响应
           状态标签（非请求参数），保留语义。
        2. `routers/record_export.py`：loader 公共参数 `source` 由 `'realtime'` 收口为
           `'auto'`；三处 `dataSource` 缺省回退值由 `'realtime'` 改为 `'decrypted'`。
           `test_record_export.py` `test_favorites_loader_*` 断言同步为 auto/decrypted。
        3. `test_favorites.py` 解绑 `wcdb_realtime.WCDBRealtimeError`：后端 favorites
           已全部 `except Exception` 通用捕获，测试侧改用 `RuntimeError` 触发同一路径，
           删除该文件对 `wcdb_realtime` 的 import。
        4. 删除 `chat_export_service._materialize_voice` 的 native realtime 语音回退块
           （`WCDB_REALTIME.ensure_connected` + `_wcdb_exec_query` 扫描 `media_*.db`）；
           保留先读 decrypted `media_db_path` `VoiceInfo` 的直读路径。归档对应纯 realtime
           回退测试方法 `test_materialize_voice_falls_back_to_realtime_media_database`，
           清理该测试文件未用的 `threading` import。
        5. `routers/chat.py` 命名债收口：局部变量 `wcdb_display_names`→`fallback_display_names`、
           `wcdb_avatar_urls`→`fallback_avatar_urls`（跨辅助函数参数/kwargs 一致改名，行为不变）；
           trace 日志键 `wcdb-fallback:loaded`→`fallback:loaded`、
           `wcdbDisplayNameCount`→`fallbackDisplayNameCount`、
           `wcdbAvatarUrlCount`→`fallbackAvatarUrlCount`。无测试断言这些旧键名。
        6. 零调用死函数删除（全仓 grep 确认仅定义、无跨模块/测试引用）：`chat.py`
           `_is_chat_realtime_available`（恒 False）、`_decrypted_sessions_available`；
           `chat_export_service.py` `_seal_html_export_with_native`（调用已剥离的
           `native_integrity.seal_export`）；`sns.py` `_count_sns_timeline_rows_in_decrypted_sqlite`、
           `_sns_cache_key_from_path`、`_get_sns_cover`。
        7. `chat_realtime_reader.py` 清除 4 个零引用内部死函数：`fetch_daily_counts_via_exec`、
           `fetch_anchor_via_exec`、`read_all_realtime_message_rows` 及其唯一调用方
           `fetch_all_rows_via_exec_paged`（文件 1501→1281 行）；对外 `fetch_context_via_exec` /
           `fetch_rows_via_exec` / `fetch_rows_via_cursor` / `iter_realtime_message_rows` /
           `count_realtime_message_rows_via_exec` 接口仍被三文件 native 链引用，待整链解绑后归档。
        8. `record_export.py` 通用 HTML 模板硬编码“实时库”改为按 `dataSource` 动态显示
           “已解密数据/实时库”；txt 缺省 `dataSource` 由 `'realtime'` 改为 `'decrypted'`。
      - **剩余阻塞（#20/#21，不变）**：`chat.py`/`sns.py`/`chat_export_service.py` 双源
        realtime 分支、`chat_realtime_reader.py`、薄壳其余 wrapper 仍交织在 decrypted 读取路径
        上，且仍由一批混测 patch 绑定；须逐端点成套改写/归档测试后才能物理剥离顶层 import，
        不可半拆。日志字段名残留（`wcdb-fallback`/`wcdbDisplayNameCount` 等）属命名债，不影响
        free 链路返回。
      - **round20 复核（sns/chat 可达死函数二次收口 + 主链阻塞复核定稿）**：后端全量
        `1359 passed / 40 skipped / 0 failed / 317 subtests`；desktop
        `node --test tests/*.test.cjs` **80/80 pass**；前端 `node --test tests/*.test.mjs`
        **68/68 pass**、`vitest run` **56/56 passed（10 文件）**。本轮安全清理：
        1. `routers/sns.py` 删除 5 个全仓仅定义、测试零引用的顶层函数：
           `_sns_timeline_auto_cache_set`（auto 缓存唯一写者；`_sns_timeline_auto_cache_get`/
           `_sns_timeline_auto_cache_key` 仍被 timeline decrypted 回退引用，保留）、
           `_count_sns_timeline_posts_in_decrypted_sqlite`、`_to_signed_i64`、
           `_upsert_sns_timeline_rows_to_decrypted_db`（旧 realtime 同步写回快照；free 路径
           `wce_free_realtime_service.sync_sns_snapshot` 自管写回，不调用）、
           `_extract_sns_source_name`。删除点连续空行压缩至 2。
        2. `routers/chat.py` 删除零引用 helper `_get_session_table_columns`（旧 SessionTable
           PRAGMA 探测，全仓仅定义）。
        3. 主链可达性复核（free 恒定回退 decrypted）：`_resolve_chat_source_for_account` 恒返回
           `"decrypted"`；`_connect_realtime_for_chat_source` 恒 `(source, None, "")`；
           薄壳 `WCDB_REALTIME.ensure_connected` 返回 `None`、其余 wrapper 抛 `WCDBRealtimeError`。
           故 chat.py / chat_export_service.py 内所有 `source_norm=="realtime"` 与
           `rt_conn is not None` 分支在 clean-room 下均不可达；这些分支即剩余待剥死代码。
      - **剩余阻塞（#41/#43/#44，不可半拆，定稿）**：
        - `routers/chat.py`：`/api/chat/messages`、`/sessions`、`/search`、`/messages/around`、
          `/messages/anchor`、`/messages/daily_counts` 端点内 realtime 取数块；reader 三别名
          `_shared_fetch_realtime_*`；`_normalize_realtime_message_item`、
          `_fetch_realtime_message_rows(_via_exec/_via_cursor)`、`_append_full_messages_from_rows`
          等 helper 的 `rt_conn` 参数贯穿同步/渲染/收集族；wcdb_realtime import 块（97-106）。
        - `chat_export_service.py`：rt_conn 透传 30+ helper 签名（约 151 处 wcdb 匹配），
          `_resolve_export_targets`/`_collect_*` 等 realtime 守卫分支；wcdb_realtime 与 reader
          import 块。
        - `chat_realtime_reader.py` 五个对外接口、`wcdb_realtime.py` 占位薄壳：仅在上述不可达
          链与测试 patch 中被引用；成套解绑后才能物理归档。
        - 仍绑定 realtime 符号的混测（剥离前须成套改写/归档）：`test_chat_account_avatar_identity.py`、
          `test_chat_calendar_queries.py`、`test_chat_message_calendar_heatmap.py`、
          `test_imported_account_isolation.py`、`test_chat_search_index_targets.py`。
          这些测试多以 `patch.object(chat_router, "_wcdb_get_messages", side_effect=AssertionError)`
          防御性保证走 decrypted 索引；后端 `_wcdb_*` 符号一旦删除，patch 会 `AttributeError`，
          必须先把测试 patch 目标改为 decrypted 直连或归档纯 realtime 用例。
        - 媒体旧拷贝族（`routers/sns.py` 内 `_fix_sns_cdn_url`/`_detect_mp4_ftyp`/
          `_weflow_wxisaac64_keystream`/`_download_sns_remote_to_file`/`_maybe_decrypt_sns_video_file`/
          `_mime_to_ext`/`_ext_to_mime`/`_download_sns_remote_bytes` 等 13 个）是活跃模块
          `sns_media.py` 的重复死拷贝；活跃端点走 `_sns_media.*`，测试 patch 的也是 sns_media 版本。
          族内夹着仍被端点调用的转发薄壳（`_materialize_sns_remote_video`/`_best_effort_unlink`/
          `_detect_image_mime`），删除须逐个核对内部调用图，本轮暂未动，避免误删活跃薄壳。
      - **残留技术债（不阻塞运行）**：`package-lock.json` 内 `@electron/osx-sign`、
        `@electron/windows-sign`、`electron-builder-squirrel-windows`、`electron-winstaller`
        均为 `electron-builder` 的锁定传递依赖（非 package.json 直接依赖），运行时不加载；
        手动从 lockfile 摘除会破坏 `npm ci` 完整性，保留。updater 运行时依赖随 `electron-updater`
        于 round24 成套裁除，files 不再含 `node_modules` 过滤对象。
        `build-icon.cjs` 的 `pngjs` 已补声明。`wce_integrity.pyd`/`img_helper.dll`/
        `VoipEngine.dll`/`libwx_key.dylib`/SDL2/VC++ 运行库属环境性保留二进制，归属待后续核实。
      - **round21 进展（测试解绑铺垫完成 + chat.py 可达死链成套收口）**：后端全量
        `1359 passed / 40 skipped / 0 failed / 317 subtests`；前端 mjs **68/68**、vitest
        **56/56（10 文件）**；desktop **80/80**。
        1. 阶段 A 测试解绑（5 个混测文件全部改为 decrypted 直连，移除 `WCDB_REALTIME` /
           `_wcdb_*` / reader patch 绑定与 fake 连接）：`test_chat_calendar_queries.py`、
           `test_chat_message_calendar_heatmap.py`、`test_chat_search_index_targets.py`、
           `test_imported_account_isolation.py`、`test_chat_account_avatar_identity.py`。
           复核：`tests/` 目录已无 `chat_realtime_reader` / `wcdb_realtime` 模块 import，
           无 `patch.object(WCDB_REALTIME, …)` / `_wcdb_*` 绑定（`test_macos_capture_*`
           抓取族的 `capture_native_wcdb_key` / `preflight_native_wcdb_capture` 属保留族，
           不在剥离范围）。
        2. `routers/chat.py` 删除旧 realtime 同步死链：`_collect_realtime_rows_for_session`、
           `_sync_chat_realtime_messages_for_table`（仅被已删旧同步主体与 messages
           self-heal 回退块调用）；messages self-heal 块移除 `WCDB_REALTIME.ensure_connected`
           连接尝试与 realtime→decrypted 同步，保留缺表时的 decrypted 重查；删零调用
           `_realtime_sync_lock`（锁字典 `_REALTIME_SYNC_MU`/`_REALTIME_SYNC_LOCKS` 仍被删除
           账号端点的空清理循环引用，暂留）；删 native live 对比死函数
           `_sync_output_name2id_from_live`（rt_conn + `_wcdb_exec_query`，全仓零调用）。
        3. 前端请求侧 `source:'realtime'` 旧标签已清完；`stores/chatRealtime.js` 内
           `preferredSource/activeSource` 是消费 `/chat/realtime/status` 响应的状态标签
           （非请求参数），snapshotPreferred 时覆盖 decrypted，语义保留。
      - **round21 剩余阻塞（#41/#43/#44，仍不可半拆）**：
        - `routers/chat.py`：`/messages`、`/sessions`、`/messages/around` 端点的
          `if source_norm=="realtime"` 双源 if-else 块与 decrypted 块共享 rows/meta/helper
          变量；5 个纯 realtime fetch helper（`_fetch_realtime_message_rows`、
          `_via_exec`、`_context_via_exec`、`_via_cursor`、`_sort_realtime_rows_chronological`）、
          `_normalize_realtime_message_item`/`_coerce_realtime_blobish_value`、
          `_realtime_message_table_name`/`_db_path`；reader 三别名与 wcdb_realtime import 块。
          `daily_counts`/`anchor` 端点 `_connect_realtime_for_chat_source` 仅取 source_norm、
          rt_conn 未用，可先换成 `_resolve_chat_source_for_account`（等价，低风险）。
        - `chat_export_service.py`：约 130 处 realtime/wcdb 匹配，rt_conn 透传 10+ helper
          签名（2061/2150/2782/2895/2919/3128/3160/3195/3243/3691…），双源守卫分支；
          须随 chat.py 主链成套改签名后剥离。
        - `chat_realtime_reader.py` 五接口、`wcdb_realtime.py` 占位薄壳：仅余上述不可达
          链引用；两主文件 import 移除后才能物理归档。
        - 扫描确认的零调用但属 decrypted/路径基础工具的候选（保守保留，未删）：
          `_best_effort_upsert_output_name2id_rows`、`_ensure_session_last_message_table`、
          `_resolve_db_storage_message_paths`；`_ensure_decrypted_message_tables` 仍被
          `test_realtime_sync_table_creation.py:83` 直接调用。

      - **round22 进展（chat.py 主链双源块物理剥离为 decrypted 直链）**：后端全量
        `1359 passed / 40 skipped / 0 failed / 317 subtests`；前端 mjs **68/68**、vitest
        **56/56（10 文件）**；desktop **80/80**。
        1. `routers/chat.py` 三端点 realtime if 块整段剥离，decrypted 块提升为顺序代码：
           `/messages`（ensure_connected 回退块 + realtime 取数 while 块，decrypted
           `_collect_chat_messages` 块去一层缩进）、`/sessions`（session.db 读取包装、
           last-meta if/else、preview_mode realtime 覆盖、realtime 昵称覆盖分支）、
           `/messages/around`（整段 realtime 取数/窗口/return，decrypted 路径自洽）。
           `daily_counts`/`anchor`/`around` 的 `_connect_realtime_for_chat_source` 全部
           换成 `_resolve_chat_source_for_account` + `rt_error=""`（行为等价，free 恒
           decrypted）；该包装函数已零调用并删除。
        2. 成套删除 10 个纯 realtime 死 helper：`_realtime_message_table_name`、
           `_realtime_message_db_path`、`_session_row_name`、`_coerce_realtime_blobish_value`、
           `_normalize_realtime_message_item`、`_fetch_realtime_message_rows`、
           `_fetch_realtime_message_rows_via_exec`、`_fetch_realtime_message_context_via_exec`、
           `_fetch_realtime_message_rows_via_cursor`、`_sort_realtime_rows_chronological`。
        3. 移除 `chat_realtime_reader` 三别名 import 块与 `wcdb_realtime` 七符号
           import 块（`WCDBRealtimeError`/`WCDB_REALTIME`/cursor/exec/batch/get_messages/
           get_sessions/open_cursor）；移除 `_load_group_nickname_map`、
           `_postprocess_full_messages` 两个未用 `rt_conn` 死参数。
        4. 测试收尾：`test_chat_calendar_queries.py` 残留的
           `monkeypatch.setattr(chat, "_connect_realtime_for_chat_source", …)` 绑定解绑
           （函数已删）；全仓 `_connect_realtime_for_chat_source` 代码/测试零残留。
        5. chat.py 保留项（不影响运行，属命名债或活跃 free 链）：入参
           `source=realtime/auto` 兼容解析；账号上下文响应的 `realtime*` 字段名；
           注释/WCDB_CT_ 表列名；`_wcdb_resolve_account_native_wxid`（account_identity
           来源，free 下走目录名推导，前缀带 wcdb）；`/chat/realtime/status`、`/sync`、
           `/sync_all`、SSE 等活跃 free 端点（走 `wce_free_realtime_service`，保留）。
      - **round22 剩余阻塞（#43/#44，仍不可半拆）**：
        - `chat_export_service.py`：约 128 处 realtime/wcdb 匹配，rt_conn 透传 10+ helper
          签名（3691/3995/4205/4273/4360/4584/4658/5206/5587/5959…）；三处 source 归一化
          （1649 创建任务、1959 主流程、4000 targets preview）仍经 `WCDB_REALTIME.ensure_connected`
          占位薄壳判定；realtime 专用 helper：`_normalize_realtime_session_rows`(3785)、
          `_normalize_realtime_message_item_for_export`(4132，测试直调)、
          `_iter_realtime_rows_for_conversation`(4203)、realtime 计数/迭代器封装(4273/4360)。
          须先把 free source 归一化对齐 `_resolve_chat_source_for_account`（恒 decrypted），
          逐端点核验 decrypted 导出返回字段完整，再成套改 helper 签名并归档 reader/wrapper。
        - `chat_realtime_reader.py` 五接口、`wcdb_realtime.py` 占位薄壳：现仅被
          `chat_export_service.py` import（chat.py 已脱离）；#43 完成后才能物理归档到
          `tmp/removed_native_modules/`。

      - **round23 进展（export_service 深剥离 + 两模块物理归档 + source 死形参链收口）**：
        后端全量 `1359 passed / 40 skipped / 0 failed / 317 subtests`；前端 mjs
        **68/68**、vitest **56/56（10 文件）**；desktop **80/80**。
        1. `chat_export_service.py` 三个独立函数的 realtime 分支整段剥离，decrypted 块
           提升为顺序代码：`_resolve_export_targets`（realtime 会话读取 →
           `_load_export_session_targets`/contact/message targets）、
           `_estimate_conversation_message_count`（realtime 计数 → db_paths 循环 COUNT）、
           `_iter_rows_for_conversation`（realtime 迭代 → db_paths 循环 yield `_Row`）。
           targets preview 的 realtime 昵称/会话分支、主流程索引 realtime elif、昵称段
           realtime 缓存（恒空 `wcdb_display_cache` + `_wcdb_get_display_names` extra 兜底）
           一并剥除。
        2. 成套删除随之零调用的死函数：`_normalize_realtime_session_rows`、
           `_iter_realtime_rows_for_conversation`；reader 导入（exec/iter 两接口）解绑移除；
           整块 `from .wcdb_realtime import (...)`（`WCDB_REALTIME`/`WCDBRealtimeError` +
           8 个 wrapper 别名）移除；`realtime` 连接块（`rt_conn=None` + ensure_connected +
           realtime_connected trace）剥除。
        3. 三处 source 归一化（创建任务、主流程、targets preview）统一加 free 提前
           decrypted 判定：`WCE_FREE_BACKEND=1` 或 (`auto` 且 `account_prefers_decrypted_snapshot`)，
           消除占位薄壳 ensure_connected 返回 None 不抛而把 free 快照误判 realtime 的风险。
        4. rt_conn 签名透传链成套清理：8 个 helper 移除 `rt_conn` 形参，15 处
           `rt_conn=rt_conn,` 调用关键字同步删除；`self_username` 改为不传连接走目录名推导。
        5. source 死形参透传链（#45）成套收口：8 个 helper（targets/count/iter/probe×2/
           json/txt/html）移除 `source` 形参，15 处调用与 dict 组装内 `source=source_norm`/
           `source=source` 透传行删除；`_write_conversation_excel` 为 `**kwargs`，仅删上层
           dict 内 source 行。对外入口 `create_job`/`build_chat_export_targets_preview`/
           `get_chat_export_targets_preview` 保留 `source` 入参用于归一化与 fallback meta。
        6. 两模块物理归档：`chat_realtime_reader.py`（43454B，仅 stdlib）与
           `wcdb_realtime.py`（4097B 纯占位薄壳，仅 stdlib）移入
           `tmp/removed_native_modules/`；src 内 `chat_realtime_reader|wcdb_realtime|
           WCDB_REALTIME` 代码引用为 0（docs 历史记录除外），打包脚本/配置/前端零按名引用。
        7. 命名债收口：`_wcdb_resolve_account_native_wxid` 在 chat.py/export_service 对齐
           account_identity 正式名 `resolve_account_native_wxid`；三处 fetch 阶段标识
           `*.realtime_fetch` → `*.decrypted_fetch`；trace 事件 `realtime_autosync_pause_skipped`
           → `autosync_pause_skipped`；prepared 直出任务 options `"source": "realtime"`
           → `"decrypted"`；`humanize_wcdb_failure` → `humanize_realtime_failure`，兜底
           文案去掉 WCDB 称谓；`platform_support` 的 `realtime_wcdb` 能力标记由
           `system == "windows"` 改为恒 `False`（前端不消费该字段）；前端 sns.vue 死匹配的
           `'wcdb realtime not available'` 旧错误串移除。
        8. 保留边界复核续轮（#46/#47/#48/#49）：后端全量 `1359 passed / 40 skipped /
           317 subtests`；前端 mjs **68/68**、vitest **56/56（10 文件）**；desktop **80/80**。
           - #46 desktop 遗留 env 防御死函数已删除：`main.cjs` `clearLegacyWcdbEnvironment`
             （9 个 `WECHAT_TOOL_WCDB_SIDECAR*`/`WECHAT_TOOL_KOFFI_DIR`/`wcdb_sidecar`
             env 名清单）及其唯一调用点整套移除；后端 src 对这些 env 零读取，测试零引用。
             备份 `tmp/main.cjs.bak1`。
           - #47 capability 契约键名中性化：`platform_support.py` 键
             `realtime_wcdb`/`realtime_wcdb_note` → `native_realtime`/`native_realtime_note`
             （值恒 False，note 文案保留 clean-room 快照提示）；`system.py` 原样透传 capabilities
             字典；`tests/test_macos_platform_support.py` 断言键同步改名；前端与其他后端模块零消费。
           - #48 活跃模块历史注释中性化：chat.py/sns.py/chat_export.py/chat_media.py/
             decrypt.py/chat_export_service.py/chat_helpers.py/media_helpers.py/
             account_source_policy.py 及前端 BizMessages.vue/wrapped/index.vue/sns.vue 中
             指向已剥离旧 native 链的 WCDB 注释/docstring 改为中性表述；注释层 WCDB 清零。
             保留未改：DB 协议事实注释（compression type 枚举、SQLCipher/WCDB 页格式、
             sqlite/WCDB 列存储描述）。
           - #49 六类保留边界逐项核实，结论与理由见下「保留边界」段。
        9. 账号上下文链深剥离（#50/#51）：后端全量 `1359 passed / 40 skipped /
           317 subtests`；前端 mjs **68/68**、vitest **56/56（10 文件）**；desktop **80/80**。
           - #50 死形成套清理：`_resolve_account_self_display_name` 的
             `allow_native_connection`/`expected_db_storage_dir` 两个未引用形参删除；
             `_chat_account_context_public` 的 `allow_native_display_name` 形参及两处调用点
             传参同步移除；引用面封闭在 chat.py 内。
           - #51 恒空 native 状态常量化：`_chat_account_context_public` 内旧 native 连接状态
             `realtime_status` 空 dict 及其 `dll_present/key_present/db_storage_dir/
             session_db_path/connected/error/failure_reason/retry_after_seconds` 读取链移除；
             不可达的原生失败原因诊断分支（dll/key/db_storage/session_db 四条中文兜底文案）
             删除；`realtime_available` 恒 False、`realtime_db_storage/session_db` 恒空、
             `recent_failure` 恒 False。响应字段名（`realtime` 块、`realtimeAvailable`、
             `dataSourceStatus`、`defaultSource` 等）全部保留，仅值来源常量化，前端 store/
             横幅与既有测试契约不变。`identity_status` 改为直接构造
             `{"db_storage_dir": db_storage_path}` 供 wxid 推导。
        10. 遗留项收口（#53/#54）：后端全量 `1359 passed / 40 skipped /
           317 subtests`；前端 mjs **68/68**、vitest **56/56（10 文件）**；desktop **80/80**。
           - #53 账号上下文源选择彻底归一 decrypted：删除 `realtime_preferred`/`active_source`/
             `fallback_active`/`fallback_reason`/`recent_failure` 旧双源选择结构；
             `defaultSource`/`dataSourceStatus.preferredSource`/`activeSource` 恒 `decrypted`，
             兜底 meta 传 decrypted/空 reason；`db_storage_path`/`wxid_dir` 仍保留给密钥上下文
             响应字段（`dbStoragePath`/`wxidDir`/`dataSourcePath`/wxid 推导）。前端视图仅消费
             `fallbackActive`，不据此渲染源标签；无测试断言 `realtime` 源标注。
           - #54 初评结论为"默认禁用、暂保留"；round24 经用户拍板（自用、平常不打包、不留
             付费引导），该接线连同付费引流一并成套裁除，处置见第 11 条。
        11. 自动更新与付费引导成套裁除（#56–#60）：后端全量 `1359 passed / 40 skipped /
           317 subtests`；前端 mjs **68/68**、vitest **56/56（10 文件）**；desktop **80/80**。
           - main.cjs：移除 `electron-updater` 模块加载、`isAutoUpdateEnabled` 开关、
             `initAutoUpdater`、`checkForUpdatesInternal`/`downloadAndInstallInternal`/
             `checkForUpdatesOnStartup`、托盘"检查更新..."菜单项、四个更新 IPC
             （`app:checkForUpdates`/`app:downloadAndInstall`/`app:installUpdate`/
             `app:ignoreUpdate`）、`app:getVersion` IPC 与启动检查调用；删除
             `getTransitionUpdateInfo` 高级版付费引流硬编码（5 条 `dl.fqyw.love` 直链）及配套
             `ignoredUpdateVersion` 设置项/getter/setter、发布说明 HTML 清洗 helper
             （`looksLikeHtml`/`htmlToPlainText`/`normalizeReleaseNotes`）。通用外链
             `app:openExternalUrl` 处理器与 `ensureOutputLink` 他用，保留。
           - preload.cjs：移除 `getVersion`/`checkForUpdates`/`downloadAndInstall`/
             `installUpdate`/`ignoreUpdate`/`onDownloadProgress`/`onUpdateAvailable`/
             `onUpdateDownloaded`/`onUpdateError` 桥；`__brand` 桌面身份标记保留（多处桌面环境
             判断复用）。
           - 前端：归档 `composables/useDesktopUpdate.js`、
             `components/DesktopUpdateDialog.vue`；`app.vue` 移除更新对话框与 updater 初始化；
             `SettingsDialog.vue` 移除"更新"区块、导航项、版本号文案与手动检查处理。
           - 打包：`package.json` 移除 `electron-updater` 直接依赖与 `node_modules` files 过滤
             对象；lockfile 经 `npm uninstall` 同步，electron-updater 条目清零；electron-builder
             构建器传递依赖（`builder-util-runtime`/`lazy-val` 等）随构建器保留，运行期不加载。
           - 发布：`tools/publish-desktop-release.py`（Advanced/Unlimited 命名、`fqyw` 直链、
             `latest.yml`/`latest-mac.yml` 元数据、GitHub Release）归档至
             `tmp/removed_native_modules/tools/`。
           - 测试同步：`package-config` 断言 `electron-updater` 依赖为 undefined、files 无
             `node_modules` 规则；`renderer-cache` 切片锚点由已删的 `parseEnvBool` 改为
             `sendToRenderer`。
        12. 审计遗留三项收口（#61–#63）：后端全量 `1359 passed / 40 skipped / 317 subtests`；
           前端 mjs **68/68**、vitest **56/56（10 文件）**；desktop **80/80**。
           - #61 chat.css 打包清单补齐：`pyproject.toml` wheel include 由单列 `sns.css` 改为
             `resources/*.css`；`desktop/scripts/build-backend.cjs` PyInstaller `--add-data`
             补 `chat.css`。`wce_free_integrity.export_css("chat")` 读
             `resources/chat.css`，其与前端 `frontend/assets/css/chat.css` SHA256 一致，打包后
             聊天 HTML 导出不再退回占位样式。
           - #62 旧产物与死链：删除项目根残留 `.native-core-cache-v1/`（旧 `WCEDEP001` 派生密钥
             缓存，clean-room 链路源码已不写）；裁除 `main.cjs` `clearNativeCoreRawKeyCache`
             死函数及删号结果字段 `removed_native_core_cache`（后端不写、前端/测试不读）。
             `tmp/removed_desktop`、`tmp/removed_native_modules`、`tmp/removed_native_tests`
             三个归档目录为可逆回退备份，整目录被 `.gitignore` 忽略、运行时零引用，保留。
           - #63 计划文档状态冲突修正：P6/P8 归档措辞对齐"归档可逆保留、未物理彻底删除"现状；
             文末交接 P3/P7 由"待办/阻塞"改为"已闭环"；第 5 节加注"各 round 阻塞为当时快照"。

      - **round23 保留边界（#49 逐项复核，以下六类不影响运行、保留并固化理由）**：
        1. **source 旧输入别名集合** `{"realtime", "real-time", "wcdb"}`：位于 chat.py、
           chat_export_service.py、chat_search_index.py、biz.py、chat_contacts.py、
           source_fallback.py。接受旧前端/旧调用传入的别名；free 下经
           `_resolve_chat_source_for_account` 恒归一到 decrypted 明文库。删除集合会让旧
           传值在入口报 400，属输入兼容层，保留。
        2. **`WCDB_CT_*` DB schema 列名前缀**：chat.py 建表附加列
           （`WCDB_CT_message_content`/`WCDB_CT_source`）、chat_contacts.py 读列、
           wce_free_msgparse.py 读压缩类型列。列名与 free 贴页写入端、建表、读列三处绑定，
           改名需同步 schema/写库/解析，属数据库协议层，风险高，保留。
        3. **macOS 抓取族及其诊断字段**：`macos_native_capture.py`、
           `macos_db_key_discovery.py`、`macos_db_key_capture.py`、`macos_clone_capture.py`、
           `macos_inplace_capture.py`、`native/macos/source/wcdb_native_capture.c`；函数
           `capture_native_wcdb_key`/`preflight_native_wcdb_capture`、诊断字段
           `wcdb_profile_hits`、`.wcdb-key-tool` 路径、keys.py/inplace 内错误文案同属该族。
           这是独立平台的 macOS 数据库密钥发现功能，与 clean-room 聊天读取链无关，禁止触碰，保留。
        4. **活跃 free 实时链**：`wce_free_realtime.py`（21193B）、
           `wce_free_realtime_service.py`（6556B）、`routers/chat_realtime_sse.py`（2535B）；
           端点 `/chat/realtime/status`、`/sync`、`/sync_all`、SSE、`/api/sns/realtime/*`。
           承担 free 下 WAL 贴页增量同步与前端刷新，是现行功能链路，保留。
        5. **electron-builder 传递依赖**：`package-lock.json` 中 notarize/osx-sign/
           windows-sign/winstaller 条目经 app-builder-lib 构建链路引入，运行时不加载；
           package.json 直接依赖仅 `ffmpeg-static`（`electron-updater` 已于 round24 #56–#60
           成套裁除），devDeps 为 concurrently/cross-env/electron/electron-builder/
           png-to-ico/pngjs。随构建器保留，运行期不加载旧 native 组件。
        6. **环境性保留二进制**：`img_helper.dll`、`wce_integrity.pyd`、`VoipEngine.dll`、
           SDL2/VC++ 运行库、`libwx_key.dylib` + `image_scan_helper`（后者由
           `desktop/scripts/build-macos-image-helper.cjs` 从 `image_scan_helper.c` 编译，
           manifest 在 `macos-image-helper-manifest.json`）；ffmpeg-static 走打包资源目录。
           属平台运行/媒体转写辅助，保留。

        - **本轮已处置、不再属保留边界**：desktop `main.cjs`
          `clearLegacyWcdbEnvironment` env 防御死函数已成套删除（#46，后端零读这些 env）；
          capability 键 `realtime_wcdb`/`realtime_wcdb_note` 已中性化为
          `native_realtime`/`native_realtime_note`（#47）；活跃模块注释/docstring 中的
          旧 native 链 WCDB 措辞已中性化、注释层 WCDB 清零（#48）。
        - **保留的协议事实注释（非旧 native 链）**：wce_free_msgparse.py 的 compression
          type 枚举说明、wechat_decrypt.py 的 SQLCipher/WCDB 页格式、sns.py 的 sqlite/WCDB
          列存储描述，属数据库协议知识，未改。
        - **已处置（#50/#51）**：`_resolve_account_self_display_name` 的
          `allow_native_connection`/`expected_db_storage_dir` 死形参及 `allow_native_display_name`
          传参链已删；`_chat_account_context_public` 内恒空 `realtime_status` 读取链、不可达的
          原生失败原因诊断分支已移除，响应字段保留契约、值常量化。
        - **已处置（#53）**：`_chat_account_context_public` 旧双源选择结构
          （`realtime_preferred`/`active_source`/`fallback_active`/`fallback_reason`/
          `recent_failure`）已删除，账号上下文源标注恒 `decrypted`；密钥上下文字段
          （`dbStoragePath`/`wxidDir`/`dataSourcePath`）保留。
        - **已处置（#56–#60，round24）**：`electron-updater` 依赖、桌面更新接线与
          高级版付费引流硬编码已成套裁除（main/preload/前端 composable 与对话框/打包 files
          过滤/付费发布脚本）。用户定位为自用、平常不打包，不留付费引导；详见第 11 条。

### 阶段状态交接

- **P5 簇已归档（round12，已闭环）**：9 个 native_core 簇模块 + 三桥 + export/database 叶子均在
  `tmp/removed_native_modules/`；`chat_realtime_reader.py`、`wcdb_realtime.py` 占位薄壳后续亦在
  round23 #44 物理归档。当前 src/ 运行代码与测试对 `wcdb_realtime`/`chat_realtime_reader`/
  `native_core_*` 的 import 引用为 0（docs 历史记录除外），运行链路不加载 native 族。
- **P3 后端 realtime 分支已成套剥离（#41/#42/#43/#44/#45，round23 闭环）**：`routers/chat.py`、
  `routers/sns.py`、`chat_export_service.py` 旧 native realtime 分支与顶层 `wcdb_realtime` import
  已整段剥除，reader/wrapper 物理归档；source 归一化恒走 decrypted 明文库。后端全量回归
  `1359 passed / 40 skipped / 317 subtests`，无 decrypted 回归。活跃 free 实时链
  （`wce_free_realtime*`、`routers/chat_realtime_sse.py`、`/sync` SSE）属保留边界，不在剥离范围。
- **P7 desktop 打包/PKI/native-core 装配链已成套裁除（#35/#46/#56–#60，闭环）**：旧签名/私有
  PKI/native-core 引导脚本与 src 模块归档至 `tmp/removed_desktop/`；`package.json` 无
  beforePack/afterPack/afterSign/签名/PKI/publish 配置，electron-updater 与高级版付费引导一并裁除。
  desktop `node --test` 当前 **80/80**。round12 记录的 `225 用例 / 215 pass / 10 fail` 为剥离
  早期历史基线，10 个失败对应已归档的 native 打包/PKI/CI/冒烟遗留链，不构成当前待办。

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
- clean-room 替代对照：`docs/WeChatDataAnalysis-逆向调查与本地实现总报告.md`（57-59、131-137、243 行附近）。引用矩阵临时脚本已随 P8 清理；引用以 `grep` 现网检索为准。
