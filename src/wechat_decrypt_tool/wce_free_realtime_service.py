# -*- coding: utf-8 -*-
"""wce_free_realtime_service —— 把 clean-room 实时引擎接到 API 层。

职责：
- 解析账号目录 -> 已解密库目录（WCE_FREE_OUTPUT_DIR / output/databases/<账号>）
- 从 account_keys.json 取 db_key
- 单例引擎 + 后台 2s 轮询
- 给 SSE 用的事件过滤（username / since_local_id）
"""
from __future__ import annotations

import os
import queue
from pathlib import Path
from typing import Any, Iterator

from .key_store import get_account_keys_from_store
from .wce_free_realtime import RealtimeEngine, canonical_account, get_engine, sse_event


def _decrypted_root() -> Path:
    raw = os.environ.get("WCE_FREE_OUTPUT_DIR", "").strip()
    if raw:
        return Path(raw).expanduser()
    return Path.cwd() / "output" / "databases"


def resolve_decrypted_dir(account_dir: Path) -> Path:
    return _decrypted_root() / canonical_account(Path(account_dir).name)


def resolve_source_account_dir(account_dir: Path) -> Path | None:
    """已解密账号目录 -> 微信源账号目录（含 db_storage 的那一层）。

    路径来自 account_keys.json 记录的来源信息，不再猜测账号名。
    """

    names = [Path(account_dir).name, canonical_account(Path(account_dir).name)]
    for name in dict.fromkeys(n for n in names if n):
        keys = get_account_keys_from_store(name)
        raw_wxid = str(keys.get("db_key_source_wxid_dir") or "").strip()
        if raw_wxid:
            wxid_dir = Path(raw_wxid).expanduser()
            if (wxid_dir / "db_storage").is_dir():
                return wxid_dir
        raw_storage = str(keys.get("db_key_source_db_storage_path") or "").strip()
        if raw_storage:
            wxid_dir = Path(raw_storage).expanduser().parent
            if (wxid_dir / "db_storage").is_dir():
                return wxid_dir
    return None


def ensure_engine(account_dir: Path, *, interval: float = 2.0, start: bool = True) -> RealtimeEngine:
    account_dir = Path(account_dir)
    decrypted = resolve_decrypted_dir(account_dir)
    key = str(get_account_keys_from_store(account_dir.name).get("db_key") or "")
    if not key:
        raise RuntimeError("account_keys.json 里没有这个账号的 db_key")
    source_dir = resolve_source_account_dir(account_dir)
    if source_dir is None and (account_dir / "db_storage").is_dir():
        source_dir = account_dir
    if source_dir is None:
        raise RuntimeError("未找到微信源数据库目录，无法刷新消息")
    if not decrypted.is_dir():
        raise RuntimeError("未找到账号的解密数据库目录，请先完成解密")
    engine = get_engine(source_dir, decrypted, key)
    if start:
        engine.start(interval=interval)
    return engine


def sync_chat_snapshot(account_dir: Path) -> dict[str, Any]:
    """Immediately refresh the local snapshot, reporting errors to callers."""
    engine = ensure_engine(account_dir, start=False)
    with engine._lock:
        events = engine.loop_once(chat_only=True)
        if engine.stats.get("last_error"):
            raise RuntimeError(str(engine.stats["last_error"]))
        return {"status": "success", "backend": "wce_free", "updated": len(events),
                "pages_applied": engine.stats.get("pages_applied", 0)}


def iter_events(
    engine: RealtimeEngine,
    *,
    username: str | None = None,
    since_local_id: int = 0,
    heartbeat_seconds: float = 15.0,
    ready_payload: dict[str, Any] | None = None,
    max_events: int = 0,
) -> Iterator[str]:
    """同步生成器：先发 ready，再逐条发 message，空闲时发心跳。"""
    q = engine.subscribe()
    sent = 0
    idle = 0.0
    try:
        if ready_payload is not None:
            yield sse_event(ready_payload)
        while True:
            try:
                event = q.get(timeout=1.0)
            except queue.Empty:
                idle += 1.0
                if idle >= heartbeat_seconds:
                    idle = 0.0
                    yield sse_event({"type": "heartbeat", "ts": int(__import__("time").time())})
                continue
            idle = 0.0
            if username and str(event.get("username") or "") != username:
                continue
            local_id = int(event.get("message", {}).get("localId") or 0)
            if since_local_id and local_id <= since_local_id:
                continue
            sent += 1
            yield sse_event(event, event_id=f"{event.get('username', '')}:{local_id}")
            if max_events and sent >= max_events:
                return
    finally:
        engine.unsubscribe(q)


__all__ = [
    "ensure_engine",
    "iter_events",
    "resolve_decrypted_dir",
    "resolve_source_account_dir",
    "sync_sns_snapshot",
]


def sync_sns_snapshot(account_dir: Path) -> dict[str, Any]:
    """clean-room 朋友圈增量：把源库 sns.db 的 WAL 增量贴到明文库，返回同步结果。

    与聊天链路共用同一个引擎（只读源库，不做任何注入）。
    """

    account_dir = Path(account_dir)
    before = _sns_snapshot_version(account_dir)
    engine = ensure_engine(account_dir)
    pages_before = engine.stats.get("pages_applied", 0)
    engine.poll(only={"sns.db"})
    pages_after = engine.stats.get("pages_applied", 0)
    after = _sns_snapshot_version(account_dir)
    return {
        "status": "ok" if after else "noop",
        "changed": max(0, int(pages_after - pages_before)),
        "prepared": 0,
        "unchanged": 0,
        "upserted": 0,
        "snapshotChanged": bool(before and after and before != after),
        "snapshotVersion": after,
        "highwaterAdvanced": False,
        "scanned": 0,
        "backend": "wce_free",
    }


def _sns_snapshot_version(account_dir: Path) -> str:
    """与 routers/sns.py::_build_sns_snapshot_status 同口径的版本串。"""

    import hashlib
    import json as _json

    db_path = Path(account_dir) / "sns.db"
    parts: list[tuple[str, int, int]] = []
    for candidate in (db_path, Path(f"{db_path}-wal")):
        try:
            stat = candidate.stat()
        except OSError:
            continue
        parts.append((candidate.name, int(stat.st_mtime_ns), int(stat.st_size)))
    if not parts:
        return ""
    payload = _json.dumps(parts, ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]
