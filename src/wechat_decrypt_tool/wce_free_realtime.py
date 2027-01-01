# -*- coding: utf-8 -*-
"""wce_free_realtime —— clean-room 实时监听（不依赖 native broker/client）。

原理：微信写库先进 `-wal`。我们不整库重解，只把 `-wal` 里**属于当前这一轮**的帧
逐页解密，按页号覆盖到已导出的明文库上；然后按 `local_id` 水位线取出新消息。

- 帧 salt 必须等于 WAL 头 salt；不等的帧是上一轮残留（本机实测 99% 的库都是这种），
  重放会把新数据打回旧版本，所以直接跳过。
- WAL 被 checkpoint/reset（文件变小、头 salt 变化）时，退化为整库重解一次。
- 会话名反查：`Msg_<md5>` 的表名就是 `md5(username)`（本机 640/872 命中，其余是
  没有消息的陈旧会话），因此可以准确给出消息属于哪个会话。
"""
from __future__ import annotations

import hashlib
import json
import os
import queue
import shutil
import struct
import tempfile
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from . import wce_free_crypto as crypto
from . import wce_free_msgparse as msgparse

from .sqlite_wal import _checksum, merge_wal_snapshot

_ACCOUNT_SUFFIX_RE = re.compile(r"_[0-9a-f]{4}$")
_MESSAGE_DB_RE = re.compile(r"^(message|biz_message)_\d+\.db$")
_MEDIA_DB_RE = re.compile(r"^media_\d+\.db$")
# Keep source selection separate from message scanning. Resource updates may
# arrive after the message, without changing the conversation or message DB.
_CHAT_DATABASES = frozenset({
    "session.db", "contact.db", "message_revoke.db",
    "message_resource.db", "hardlink.db", "head_image.db", "emoticon.db",
})
_BACKGROUND_DATABASES = frozenset({"sns.db", "favorite.db", "general.db"})
PAGE = crypto.PAGE


def _is_chat_source(name: str) -> bool:
    # VoiceInfo lives in media shards. Only message shards have Msg_* tables.
    return (name in _CHAT_DATABASES
            or bool(_MESSAGE_DB_RE.match(name) or _MEDIA_DB_RE.match(name)))


def canonical_account(name: str) -> str:
    return _ACCOUNT_SUFFIX_RE.sub("", str(name or "").strip())


def md5_hex(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest()


class WalTailer:
    """Mirror committed, checksum-valid source pages into an atomic local snapshot."""

    def __init__(self, source: Path, plain: Path, key: bytes) -> None:
        self.source, self.plain, self.key = Path(source), Path(plain), key
        self.plain_salt = ""
        self.wal_salt = None
        self.wal_offset = 0
        self.pages_applied = 0
        self.full_rebuilds = 0
        self._source_signature = None
        self._wal_signature = None
        self._checksum_state = None
        self._initialized = False

    @staticmethod
    def _signature(path: Path):
        try:
            st = path.stat()
            return (st.st_size, st.st_mtime_ns, st.st_ino)
        except FileNotFoundError:
            return None

    def _inputs(self):
        wal = self.source.with_name(self.source.name + "-wal")
        before = (self._signature(self.source), self._signature(wal))
        if before[0] is None:
            raise FileNotFoundError(self.source)
        database = self.source.read_bytes()
        wal_data = wal.read_bytes() if before[1] is not None else b""
        after = (self._signature(self.source), self._signature(wal))
        if before != after:
            raise RuntimeError("source database changed while taking snapshot; retry")
        return database, wal_data, after

    def _replace_pages(self, pages, *, truncate_pages=None, base_bytes=None):
        source = self.source.resolve()
        output_path = self.plain.resolve()
        if source == output_path:
            raise ValueError("source and output database must be different")
        for parent in self.source.absolute().parents:
            source_root = parent.resolve()
            if parent.name.lower() == "db_storage" and (output_path == source_root or source_root in output_path.parents):
                raise ValueError("refusing to write a snapshot inside the WeChat source directory")
        self.plain.parent.mkdir(parents=True, exist_ok=True)
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(prefix=".wce-refresh-", suffix=".db", dir=self.plain.parent, delete=False) as output:
                tmp = Path(output.name)
                if base_bytes is None:
                    with self.plain.open("rb") as previous:
                        shutil.copyfileobj(previous, output, 1024 * 1024)
                else:
                    output.write(base_bytes)
                for pgno, page in pages.items():
                    if pgno == 1:
                        page = crypto.MAGIC + page[16:18] + b"\x01\x01" + page[20:]
                    output.seek((pgno - 1) * PAGE)
                    output.write(page)
                if truncate_pages is not None:
                    output.truncate(truncate_pages * PAGE)
                output.flush()
                os.fsync(output.fileno())
            os.replace(tmp, self.plain)
            tmp = None
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)

    def rebuild(self) -> None:
        database, wal, signatures = self._inputs()
        if len(database) < PAGE or len(database) % PAGE:
            raise ValueError("encrypted database is incomplete")
        merged, info = merge_wal_snapshot(database, wal, PAGE)
        salt = database[:16]
        enc_key, mk = crypto.key_pair(self.key, salt)
        # decrypt_page verifies every page HMAC, including committed WAL pages.
        pages = {i // PAGE + 1: crypto.decrypt_page(enc_key, mk, merged[i:i + PAGE], i // PAGE + 1)
                 for i in range(0, len(merged), PAGE)}
        if (self._signature(self.source), self._signature(self.source.with_name(self.source.name + "-wal"))) != signatures:
            raise RuntimeError("source database changed while decrypting; retry")
        self._replace_pages(pages, truncate_pages=len(merged) // PAGE, base_bytes=b"")
        self.plain_salt = salt.hex()
        self.wal_salt = wal[16:24] if wal else None
        self.wal_offset = 32 + info["committed_frames"] * (24 + PAGE) if wal else 0
        self._checksum_state = None
        if wal:
            magic = struct.unpack_from(">I", wal)[0]
            endian = "<" if magic == 0x377f0682 else ">"
            state = _checksum(wal[:24], endian)
            for off in range(32, self.wal_offset, 24 + PAGE):
                state = _checksum(wal[off + 24:off + 24 + PAGE], endian,
                                  _checksum(wal[off:off + 8], endian, state))
            self._checksum_state = state
        self._source_signature = signatures[0]
        self._wal_signature = signatures[1]
        self._initialized = True
        self.full_rebuilds += 1

    def sync(self) -> bool:
        wal_path = self.source.with_name(self.source.name + "-wal")
        source_signature = self._signature(self.source)
        wal_signature = self._signature(wal_path)
        if not self._initialized or not self.plain.is_file() or source_signature != self._source_signature:
            self.rebuild()
            return True
        if wal_signature is None:
            if self.wal_salt is not None:
                self.rebuild()
                return True
            return False
        if wal_signature == self._wal_signature:
            return False
        wal = wal_path.read_bytes()
        if (self._signature(self.source), self._signature(wal_path)) != (source_signature, wal_signature):
            raise RuntimeError("source WAL changed while reading; retry")
        if len(wal) < 32:
            raise ValueError("incomplete WAL header")
        magic, version, page_size = struct.unpack_from(">III", wal)
        if magic not in (0x377f0682, 0x377f0683) or version != 3007000 or page_size != PAGE:
            raise ValueError("invalid WAL header")
        endian = "<" if magic == 0x377f0682 else ">"
        checksum = _checksum(wal[:24], endian)
        if checksum != struct.unpack_from(">II", wal, 24):
            raise ValueError("invalid WAL header checksum")
        salt = wal[16:24]
        if self.wal_salt != salt or len(wal) < self.wal_offset:
            self.rebuild()
            return True
        if self.wal_offset > 32:
            previous_frame_checksum = struct.unpack_from(">II", wal, self.wal_offset - (24 + PAGE) + 16)
            if previous_frame_checksum != self._checksum_state:
                self.rebuild()
                return True
        elif checksum != self._checksum_state:
            self.rebuild()
            return True
        stride = 24 + PAGE
        pending = {}
        committed = {}
        commit_offset = self.wal_offset
        commit_checksum = self._checksum_state
        checksum = self._checksum_state
        committed_size = None
        enc_key = mk = None
        for off in range(self.wal_offset, len(wal) - stride + 1, stride):
            header = wal[off:off + 24]
            if header[8:16] != salt:
                break
            pgno, dbsize = struct.unpack_from(">II", header)
            if not 0 < pgno <= 0xfffffffe:
                raise ValueError("invalid WAL page number")
            body = wal[off + 24:off + stride]
            checksum = _checksum(body, endian, _checksum(header[:8], endian, checksum))
            if checksum != struct.unpack_from(">II", header, 16):
                raise ValueError("invalid WAL frame checksum; retry")
            if off >= self.wal_offset:
                if enc_key is None:
                    enc_key, mk = crypto.key_pair(self.key, bytes.fromhex(self.plain_salt))
                pending[pgno] = crypto.decrypt_page(enc_key, mk, body, pgno)
            if dbsize:
                committed.update(pending)
                pending.clear()
                committed = {n: page for n, page in committed.items() if n <= dbsize}
                committed_size = dbsize
                commit_offset = off + stride
                commit_checksum = checksum
        if commit_offset <= self.wal_offset:
            self._wal_signature = wal_signature
            return False
        if (self._signature(self.source), self._signature(wal_path)) != (source_signature, wal_signature):
            raise RuntimeError("source WAL changed before commit; retry")
        current_pages = self.plain.stat().st_size // PAGE
        if committed_size > current_pages and any(n not in committed for n in range(current_pages + 1, committed_size + 1)):
            raise ValueError("WAL commit is missing an extension page")
        self._replace_pages(committed, truncate_pages=committed_size)
        self.wal_offset = commit_offset
        self._checksum_state = commit_checksum
        self._wal_signature = wal_signature
        self.pages_applied += len(committed)
        return True


class RealtimeEngine:
    """一个账号的实时引擎：WAL 增量 + 新消息水位线 + 订阅广播。"""

    def __init__(self, account_dir: Path, decrypted_dir: Path, key: bytes) -> None:
        self.account_dir = Path(account_dir)
        self.decrypted_dir = Path(decrypted_dir)
        self.key = key
        self.storage = self.account_dir / "db_storage"
        self._lock = threading.RLock()
        self._tailers: dict[str, WalTailer] = {}
        self._watermarks: dict[str, int] = {}
        self._scan_state: dict[str, tuple[int, int]] = {}
        self._primed = False
        self._subs: list[queue.Queue] = []
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._interval = 2.0
        self.stats = {"polls": 0, "events": 0, "pages_applied": 0, "full_rebuilds": 0,
                      "last_poll_at": 0.0, "last_error": ""}

    # ---- 订阅 ----
    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=512)
        with self._lock:
            self._subs.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            if q in self._subs:
                self._subs.remove(q)

    def _publish(self, event: dict[str, Any]) -> None:
        with self._lock:
            subs = list(self._subs)
        for q in subs:
            try:
                q.put_nowait(event)
            except queue.Full:
                pass
        self.stats["events"] += 1

    # ---- 会话名反查 ----
    def _username_map(self) -> dict[str, str]:
        mapping: dict[str, str] = {}
        plain = self.decrypted_dir / "session.db"
        if not plain.is_file():
            return mapping
        try:
            conn = sqlite3.connect(f"file:{plain}?mode=ro", uri=True)
            try:
                for (name,) in conn.execute("select username from SessionTable"):
                    if name:
                        mapping[md5_hex(str(name))] = str(name)
            finally:
                conn.close()
        except sqlite3.Error:
            pass
        return mapping

    # ---- 主循环 ----
    def _tailers_for_sources(self) -> list[WalTailer]:
        created: list[WalTailer] = []
        if not self.storage.is_dir():
            return created
        for db in sorted(self.storage.rglob("*.db")):
            if db.name.endswith("-wal"):
                continue
            if db.name not in _BACKGROUND_DATABASES and not _is_chat_source(db.name):
                continue
            rel = db.relative_to(self.storage)
            plain = self.decrypted_dir / f"{db.stem}.db"
            if not plain.parent.is_dir():
                continue
            tailer = self._tailers.get(str(rel))
            if tailer is None:
                tailer = WalTailer(db, plain, self.key)
                if plain.is_file():
                    try:
                        with open(db, "rb") as f:
                            tailer.plain_salt = f.read(16).hex()
                    except OSError:
                        pass
                self._tailers[str(rel)] = tailer
            created.append(tailer)
        return created

    def poll(self, only: set[str] | None = None, *, chat_only: bool = False) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        with self._lock:
            tailers = self._tailers_for_sources()
            if only:
                tailers = [t for t in tailers if t.source.name in only]
            if chat_only:
                tailers = [t for t in tailers if _is_chat_source(t.source.name)]
            changed = False
            contacts_changed = False
            errors = []
            failed_snapshots = set()
            if only is None and not any(_MESSAGE_DB_RE.match(t.source.name) for t in tailers):
                errors.append("未发现可刷新的消息数据库")
            for t in tailers:
                try:
                    if t.sync():
                        changed = True
                        if t.source.name == "contact.db":
                            contacts_changed = True
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"{t.source.name}: {type(exc).__name__}: {exc}")
                    failed_snapshots.add(t.plain.name)
            self.stats["last_error"] = "; ".join(errors)
            self.stats["snapshot_changed"] = changed
            self.stats["contacts_changed"] = contacts_changed
            self.stats["pages_applied"] = sum(t.pages_applied for t in tailers)
            self.stats["full_rebuilds"] = sum(t.full_rebuilds for t in tailers)
            self.stats["polls"] += 1
            self.stats["last_poll_at"] = time.time()

            if only is None:
                # 只有聊天 SSE 需要水位线扫描；朋友圈增量只要贴页，扫全库会拖到秒级
                usernames = self._username_map()
                for plain in sorted(self.decrypted_dir.glob("*.db")):
                    if not _MESSAGE_DB_RE.match(plain.name) or plain.name in failed_snapshots:
                        continue
                    try:
                        stamp = (plain.stat().st_mtime_ns, plain.stat().st_size)
                    except OSError:
                        continue
                    if self._scan_state.get(plain.name) == stamp:
                        continue      # 库没变，跳过 400 张 Msg_* 表的水位线查询
                    try:
                        events.extend(self._collect_new(plain, usernames))
                    except sqlite3.Error as exc:
                        self.stats["last_error"] = f"{plain.name}: {type(exc).__name__}: {exc}"
                        continue
                    self._scan_state[plain.name] = stamp
                self._primed = True
        return events

    def _collect_new(self, plain: Path, usernames: dict[str, str]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        try:
            conn = sqlite3.connect(f"file:{plain}?mode=ro", uri=True)
        except sqlite3.Error:
            raise
        next_watermarks = dict(self._watermarks)
        try:
            for table in msgparse.msg_tables(conn):
                key = f"{plain.name}:{table}"
                if key not in next_watermarks:
                    row = conn.execute(f'select max(local_id) from "{table}"').fetchone()
                    next_watermarks[key] = int(row[0] or 0)
                    continue        # 首轮只记水位线，不回放历史
                wm = next_watermarks[key]
                rows = list(msgparse.iter_messages(conn, table, since_rowid=wm))
                if not rows:
                    continue
                next_watermarks[key] = max(int(r["local_id"]) for r in rows)
                username = usernames.get(table[4:], "")
                for r in rows:
                    out.append({
                        "type": "message",
                        "account": canonical_account(self.account_dir.name),
                        "username": username,
                        "db": plain.name,
                        "table": table,
                        "message": {
                            "localId": r.get("local_id"),
                            "serverId": r.get("server_id"),
                            "createTime": r.get("create_time"),
                            "type": r.get("local_type"),
                            "renderType": r.get("type"),
                            "sender": r.get("sender"),
                            "content": r.get("text") or "",
                            "id": f"{plain.stem}:{table}:{r.get('local_id')}",
                            "serverIdStr": str(r.get("server_id") or ""),
                            "isSent": bool(r.get("is_send")),
                        },
                    })
        finally:
            conn.close()
        self._watermarks = next_watermarks
        return out

    def loop_once(self, *, chat_only: bool = False) -> list[dict[str, Any]]:
        events = self.poll(chat_only=chat_only)
        for e in events:
            self._publish(e)
        if self.stats.get("snapshot_changed"):
            self._publish({"type": "conversation_updated", "account": canonical_account(self.account_dir.name),
                           "contactsChanged": self.stats.get("contacts_changed", False)})
        return events

    def start(self, interval: float = 2.0) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._interval = max(0.5, float(interval))
        self._stop.clear()

        def run() -> None:
            while not self._stop.is_set():
                try:
                    self.loop_once()
                except Exception as exc:  # noqa: BLE001
                    self.stats["last_error"] = f"{type(exc).__name__}: {exc}"
                self._stop.wait(self._interval)

        self._thread = threading.Thread(target=run, name="wce-free-realtime", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)

    def status(self) -> dict[str, Any]:
        return {
            "available": not bool(self.stats.get("last_error")),
            "backend": "wce_free",
            "account": canonical_account(self.account_dir.name),
            "interval": self._interval,
            "running": bool(self._thread and self._thread.is_alive()),
            **self.stats,
            "messageDbs": len([p for p in self.decrypted_dir.glob("*.db")
                               if _MESSAGE_DB_RE.match(p.name)]),
        }


_ENGINES: dict[str, RealtimeEngine] = {}
_ENGINES_LOCK = threading.Lock()


def get_engine(account_dir: Path, decrypted_dir: Path, key: str | bytes) -> RealtimeEngine:
    account = canonical_account(Path(account_dir).name)
    key_bytes = bytes.fromhex(key) if isinstance(key, str) else bytes(key)
    with _ENGINES_LOCK:
        engine = _ENGINES.get(account)
        if engine is None:
            engine = RealtimeEngine(Path(account_dir), Path(decrypted_dir), key_bytes)
            _ENGINES[account] = engine
        return engine


def sse_event(payload: dict[str, Any], event_id: str = "") -> str:
    data = json.dumps(payload, ensure_ascii=False)
    prefix = f"id: {event_id}\n" if event_id else ""
    return f"{prefix}data: {data}\n\n"


__all__ = ["RealtimeEngine", "WalTailer", "canonical_account", "get_engine", "md5_hex", "sse_event"]
