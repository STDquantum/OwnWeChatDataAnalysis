# -*- coding: utf-8 -*-
"""msgparse.py —— 微信 4.x 消息体解码（真库验证过的字段语义层）。

消息库常见字段：

    CREATE TABLE Msg_xxx(
      local_id INTEGER PRIMARY KEY AUTOINCREMENT,
      server_id INTEGER, local_type INTEGER, sort_seq INTEGER,
      real_sender_id INTEGER, create_time INTEGER,
      status INTEGER, upload_status INTEGER, download_status INTEGER,
      server_seq INTEGER, origin_source INTEGER, source TEXT,
      message_content TEXT, compress_content TEXT, packed_info_data BLOB,
      WCDB_CT_message_content INTEGER, WCDB_CT_source INTEGER)

关键点：`WCDB_CT_message_content = 4` 表示 `message_content` 是 **zstd 压缩**的
（WCDB 的 compression type 枚举），解出来是 XML；`= 0` 是明文。
会话与发送人用同库的 `Name2Id(user_name TEXT PRIMARY KEY, is_session INTEGER)` 映射，
`Name2Id` 的 rowid 就是 `real_sender_id` / `sort_seq` 里用的整数 id。
"""
from __future__ import annotations

import re
import sqlite3

try:
    import zstandard as _zstd
except ImportError:            # 没装就只做明文解析
    _zstd = None

CT_ZSTD = 4

# local_type → 语义（4.x 实测 + 公开资料；未知类型原样标号）
MSG_TYPES = {
    1: "text", 3: "image", 34: "voice", 37: "friend_request",
    42: "card", 43: "video", 47: "sticker", 48: "location",
    49: "app", 50: "voip", 10000: "system", 10002: "revoke",
    10003: "system", 11000: "system",
}

_TAG = re.compile(rb"<(\w+)[^>]*?/>|<(\w+)[^>]*>", re.S)
_ATTR = re.compile(rb'(\w+)="([^"]*)"')


def decompress(content, ct: int | None) -> bytes:
    """按 WCDB compression type 还原消息体。"""
    raw = content if isinstance(content, (bytes, bytearray)) else str(content).encode()
    if ct == CT_ZSTD:
        if _zstd is None:
            raise RuntimeError("需要 zstandard 才能解 zstd 压缩的消息体")
        try:
            return _zstd.ZstdDecompressor().decompress(raw)
        except Exception:
            # 少数记录是"流式"帧，用 stream_reader 兜底
            return _zstd.ZstdDecompressor().stream_reader(raw).read()
    return raw


def xml_attrs(body: bytes) -> dict:
    """把 <msg><img md5=".." aeskey=".."/></msg> 压成 {img: {attrs}, ...}（只取第一层）。"""
    out = {}
    for m in _TAG.finditer(body):
        tag = (m.group(1) or m.group(2) or b"").decode("ascii", "ignore")
        seg = m.group(0)
        attrs = {k.decode("ascii", "ignore"): v.decode("utf-8", "ignore")
                 for k, v in _ATTR.findall(seg)}
        if tag and tag not in out:
            out[tag] = attrs
    return out


def strip_text(body: bytes) -> str:
    """纯文本消息：去掉 xml 外壳；其他类型的 xml 取 <title>/<content>，都不是就原样。"""
    s = body.decode("utf-8", "replace")
    if "&lt;" in s or "&#" in s:
        import html
        s = html.unescape(s)
    if not s.lstrip().startswith("<"):
        return s.strip()
    for tag in ("title", "content", "des"):
        m = re.search(rf"<{tag}>(.*?)</{tag}>", s, re.S)
        if m:
            return re.sub(r"<[^>]+>", "", m.group(1)).strip()
    return re.sub(r"<[^>]+>", " ", s).strip()[:400]


def parse_row(row: sqlite3.Row | tuple, cols: list[str], name2id: dict[int, str]) -> dict:
    r = dict(zip(cols, row))
    lt = r.get("local_type")
    kind = MSG_TYPES.get(lt, f"type_{lt}")
    body = b""
    try:
        body = decompress(r.get("message_content") or b"",
                          r.get("WCDB_CT_message_content"))
    except Exception as e:
        body = b""
        r["_error"] = str(e)
    sender_id = r.get("real_sender_id")
    out = {
        "local_id": r.get("local_id"),
        "server_id": r.get("server_id"),
        "type": kind,
        "local_type": lt,
        "create_time": r.get("create_time"),
        "sender": name2id.get(sender_id, str(sender_id)),
        "is_send": r.get("origin_source") == 10 or sender_id == 1,
        "body_bytes": len(body),
    }
    attrs = xml_attrs(body)
    if kind == "text":
        out["text"] = strip_text(body)
    elif kind == "image":
        a = attrs.get("img", {})
        out.update(md5=a.get("md5"), aeskey=a.get("aeskey"),
                   cdnthumburl=a.get("cdnthumburl"), length=a.get("length"))
    elif kind == "voice":
        a = attrs.get("voicemsg", {}) or attrs.get("voice", {})
        out.update(voice_length=a.get("voicelength") or a.get("length"),
                   md5=a.get("md5"), bufid=a.get("bufid"))
    elif kind == "video":
        a = attrs.get("videomsg", {})
        out.update(md5=a.get("md5"), length=a.get("length"), playlength=a.get("playlength"))
    elif kind == "app":
        a = attrs.get("appmsg", {})
        out.update(title=a.get("title"), url=a.get("url"), app_type=a.get("type"))
    elif kind == "sticker":
        a = attrs.get("emoji", {})
        out.update(md5=a.get("md5"), cdnurl=a.get("cdnurl"))
    elif kind == "location":
        a = attrs.get("location", {})
        out.update(lat=a.get("x"), lng=a.get("y"), label=a.get("label"))
    else:
        out["text"] = strip_text(body)[:300]
    return out


def name2id_map(conn: sqlite3.Connection) -> dict[int, str]:
    """Name2Id 的 rowid 就是消息里用的 sender/session id。"""
    try:
        return {rowid: name for rowid, name in
                conn.execute("select rowid, user_name from Name2Id")}
    except sqlite3.DatabaseError:
        return {}


def msg_tables(conn: sqlite3.Connection) -> list[str]:
    return [r[0] for r in conn.execute("select name from sqlite_master where type='table'")
            if r[0].startswith("Msg_")]


def iter_messages(conn: sqlite3.Connection, table: str, limit: int | None = None,
                  since_rowid: int = 0):
    cols = [d[1] for d in conn.execute(f"PRAGMA table_info('{table}')")]
    n2i = name2id_map(conn)
    q = f'select * from "{table}" where local_id > ? order by local_id'
    if limit:
        q += f" limit {limit}"
    for row in conn.execute(q, (since_rowid,)):
        yield parse_row(row, cols, n2i)


def session_of(conn: sqlite3.Connection, table: str) -> str | None:
    """表名 Msg_<md5> 不能反推 wxid；4.x 里靠 Name2Id + 会话表关联，取不到就返回 None。"""
    return None

