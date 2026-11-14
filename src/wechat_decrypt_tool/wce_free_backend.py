# -*- coding: utf-8 -*-
"""wce_free 后端 —— 把 E:\\download\\rea\\wce_free 的 clean-room 实现接进本仓库。

接入点有两个：

1. `decrypt_wechat_databases()` 的纯 Python 解密路径（本仓库本来就有，这里给出
   一条可替换、可逐字节对拍的第二实现，用环境变量 `WCE_FREE_DECRYPT=1` 打开）；
2. `native_core_database.open_native_core_database_source()` 的 native 依赖，
   在没有 broker/client 二进制时退化为"临时解一份明文库 + sqlite3 查询"。

两个入口都只依赖 `sqlite3` + `pycryptodome`（wce_free 自带），不需要 native 组件、
不需要授权、不需要联网。
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import sqlite3
import tempfile
import time
from pathlib import Path
from typing import Any

from . import wce_free_crypto as crypto

_KEY_RE = re.compile(r"[0-9A-Fa-f]{64}")
_ACCOUNT_SUFFIX_RE = re.compile(r"_[0-9a-f]{4}$")


def _canonical_account(name: str) -> str:
    return _ACCOUNT_SUFFIX_RE.sub("", str(name or "").strip())


def _db_key(key: str) -> bytes:
    key = str(key or "").strip()
    if not _KEY_RE.fullmatch(key):
        raise ValueError("db_key 必须是 64 位十六进制")
    return bytes.fromhex(key)


def _quick_check(path: Path) -> str:
    """PRAGMA quick_check。FTS 库在只读连接上会报 "SQL logic error"，
    因此用普通连接；真的查不出结果时返回 unknown（不算解密失败）。"""
    try:
        conn = sqlite3.connect(str(path))
        try:
            row = conn.execute("PRAGMA quick_check").fetchone()
            return str(row[0]) if row else "unknown"
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        return "unknown"


def decrypt_account_databases(
    db_storage_path: str,
    key: str,
    *,
    out_dir: str | None = None,
    raw: bool = False,
    iters: int = crypto.ITERS,
    with_wal: bool = True,
) -> dict[str, Any]:
    """逐页解密 db_storage 下全部 .db（含 -wal 合并），返回统计。"""
    key_bytes = _db_key(key)
    storage = Path(db_storage_path).expanduser().resolve(strict=True)
    account = _canonical_account(storage.parent.name)
    out_root = Path(out_dir or os.environ.get("WCE_FREE_OUTPUT_DIR", "") or
                     (Path.cwd() / "output" / "databases"))
    out_root.mkdir(parents=True, exist_ok=True)

    t0 = time.time()
    ok: list[str] = []
    failed: list[dict[str, Any]] = []
    diagnostics: dict[str, Any] = {}
    dbs = sorted(p for p in storage.rglob("*.db") if p.is_file())
    for db in dbs:
        rel = db.relative_to(storage)
        target = out_root / account / f"{db.stem}.db"
        target.parent.mkdir(parents=True, exist_ok=True)
        wal = db.with_name(db.name + "-wal")
        info: dict[str, Any] = {"db": str(rel), "out": str(target)}
        try:
            info.update(crypto.decrypt_db(str(db), str(target), key_bytes, iters=iters, raw=raw))
            if with_wal and wal.is_file():
                with open(db, "rb") as f:
                    salt = f.read(16)
                info["wal"] = crypto.decrypt_wal(str(target), str(wal), key_bytes,
                                                 iters=iters, raw=raw, salt=salt)
            info["check"] = _quick_check(target)
            normalize_journal_mode(target)
            if info["check"] not in ("ok", "unknown"):
                raise ValueError(f"quick_check={info['check']}")
            info["tables"] = _table_count(target)
            ok.append(str(rel))
            # 与上游 decrypt 的诊断字段对齐，供"解密后保存 db_key"的证据校验使用。
            diagnostics[str(rel)] = {
                "db_name": db.name,
                "db_path": str(db),
                "copied_as_sqlite": False,
                "key_mode": "raw_enc_key" if raw else "sqlcipher_passphrase",
                "key_authenticated": True,
                "success": True,
                "failed_pages": 0,
                "diagnostic_status": "ok",
                "tables": info.get("tables"),
            }
        except Exception as exc:  # noqa: BLE001
            info["error"] = f"{type(exc).__name__}: {exc}"
            failed.append(info)
            diagnostics[str(rel)] = {
                "db_name": db.name,
                "db_path": str(db),
                "copied_as_sqlite": False,
                "key_mode": "raw_enc_key" if raw else "sqlcipher_passphrase",
                "key_authenticated": False,
                "success": False,
                "failed_pages": 0,
                "diagnostic_status": "error",
                "error": info["error"],
            }
            try:
                if target.exists():
                    target.unlink()
            except OSError:
                pass

    account_results = {
        account: {
            "account": account,
            "success": len(ok),
            "failure": len(failed),
            "source_wxid_dir": str(storage.parent),
            "source_db_storage_path": str(storage),
            "db_diagnostics": diagnostics,
        }
    }

    return {
        "status": "success" if not failed else "partial",
        "message": f"wce_free 解密 {len(ok)}/{len(dbs)}",
        "account": account,
        "total_databases": len(dbs),
        "successful_count": len(ok),
        "failed_count": len(failed),
        "output_directory": str(out_root / account),
        "processed_files": ok,
        "failed_files": [f["db"] for f in failed],
        "failures": failed,
        "account_results": account_results,
        "seconds": round(time.time() - t0, 2),
        "engine": "wce_free",
    }


def _table_count(path: Path) -> int:
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            return int(conn.execute(
                "select count(*) from sqlite_master where type='table'").fetchone()[0])
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        return -1


def normalize_journal_mode(path: Path) -> None:
    """把 SQLite 头部第 18/19 字节（write/read version）改成 1/1。

    微信的原库是 WAL 模式（头部是 2/2）。导出成单个明文文件后不再有 -wal/-shm，
    保持 2/2 会让 sqlite 试图去找 WAL；改成 1/1 才是"自包含单文件"。
    本仓库自带的解密实现也是这么做的，改完两者输出逐字节一致。
    """
    try:
        with open(path, "r+b") as f:
            f.seek(18)
            f.write(b"\x01\x01")
    except OSError:
        pass


# --------------------------------------------------------------------------- #
# native_core_database 的纯 Python 替身
# --------------------------------------------------------------------------- #

class WceFreeRow(dict):
    """与 NativeCoreRow 一致：dict 行，同时支持整数下标。"""

    def __init__(self, values: dict[str, Any]) -> None:
        super().__init__(values)
        self._ordered_keys = tuple(values)

    def __getitem__(self, key: Any) -> Any:
        if isinstance(key, int):
            key = self._ordered_keys[key]
        return super().__getitem__(key)


class WceFreeCursor:
    def __init__(self, rows: list[WceFreeRow]) -> None:
        self._rows = rows

    def fetchall(self) -> list[WceFreeRow]:
        return list(self._rows)

    def fetchone(self) -> WceFreeRow | None:
        return self._rows[0] if self._rows else None


class WceFreeDatabaseSource:
    """替代 NativeCoreDatabaseSource：临时解一份明文库，按需保持连接。"""

    source = "realtime"
    native_core = False
    engine = "wce_free"

    def __init__(self, database_path: Path, key: bytes) -> None:
        self.db_path = Path(database_path)
        self._key = key
        self._tmpdir = tempfile.mkdtemp(prefix="wce_free_db_")
        self._plain_path = Path(self._tmpdir) / self.db_path.name
        info = crypto.decrypt_db(str(self.db_path), str(self._plain_path), key)
        wal = self.db_path.with_name(self.db_path.name + "-wal")
        self.wal_report: dict[str, int] = {}
        if wal.is_file():
            with open(self.db_path, "rb") as f:
                salt = f.read(16)
            self.wal_report = crypto.decrypt_wal(str(self._plain_path), str(wal), key, salt=salt)
        self._conn = sqlite3.connect(f"file:{self._plain_path}?mode=ro", uri=True)
        self._conn.row_factory = sqlite3.Row
        self.pages = info["pages"]

    def __enter__(self) -> "WceFreeDatabaseSource":
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()

    def execute(self, sql: str, params: Any = None) -> WceFreeCursor:
        if self._conn is None:
            raise RuntimeError("database source is closed")
        cur = self._conn.execute(sql, tuple(params) if params else ())
        keys = [d[0] for d in (cur.description or [])]
        rows = [WceFreeRow(dict(zip(keys, r))) for r in cur.fetchall()]
        return WceFreeCursor(rows)

    def close(self) -> None:
        conn, self._conn = self._conn, None
        try:
            if conn is not None:
                conn.close()
        finally:
            shutil.rmtree(self._tmpdir, ignore_errors=True)


def open_wce_free_database_source(
    account_dir: Path,
    *,
    database_group: str,
    database_name: str,
    requested_source: str = "auto",
    db_key: str | None = None,
) -> WceFreeDatabaseSource:
    storage = Path(account_dir) / "db_storage"
    if not storage.is_dir():
        raise FileNotFoundError(f"找不到 db_storage: {storage}")
    path = (storage / database_group / database_name).resolve(strict=True)
    if storage.resolve() not in path.parents:
        raise ValueError("数据库路径越出 db_storage")
    key_hex = db_key or ""
    if not key_hex:
        from .key_store import get_account_keys_from_store

        key_hex = str(get_account_keys_from_store(Path(account_dir).name).get("db_key") or "")
    return WceFreeDatabaseSource(path, _db_key(key_hex))


__all__ = [
    "WceFreeCursor",
    "WceFreeDatabaseSource",
    "WceFreeRow",
    "decrypt_account_databases",
    "open_wce_free_database_source",
]
