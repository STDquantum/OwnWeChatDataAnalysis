import hashlib
import asyncio
import base64
import io
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from wechat_decrypt_tool.routers import chat
from wechat_decrypt_tool.routers import chat_media
from wechat_decrypt_tool import media_helpers


def test_app_emoji_original_and_cached_gif(tmp_path, monkeypatch):
    monkeypatch.setattr(chat, "_resolve_account_dir", lambda _: tmp_path)
    monkeypatch.setattr(chat_media, "_resolve_account_dir", lambda _: tmp_path)
    monkeypatch.setattr(chat_media, "_resolve_media_path_for_kind", lambda *a, **kw: None)
    monkeypatch.setattr(chat_media, "_resolve_account_wxid_dir", lambda _: None)
    monkeypatch.setattr(media_helpers, "_lookup_emoticon_info", lambda *a: {})
    monkeypatch.setattr(media_helpers, "_get_resource_dir", lambda _: tmp_path / "cache")
    out = io.BytesIO()
    Image.new("RGB", (3, 3), "blue").save(out, "GIF")
    data = out.getvalue() + b"metadata" * 12
    digest = hashlib.md5(data).hexdigest()
    url = b"http://vweixinf.tc.qq.com/110/" + b"a" * 280
    size = bytes([128 | (len(url) & 127), len(url) >> 7])
    payload = b"\x0a\x20" + digest.encode() + b"\x12" + size + url + b"\x2a\x00"
    xml = (f"<msg><appmsg><type>8</type><appattach><emoticonmd5>{digest}</emoticonmd5>"
           f"<emojiinfo>{base64.b64encode(payload).decode()}</emojiinfo></appattach></appmsg></msg>")
    table = "Msg_" + hashlib.md5(b"alice").hexdigest()
    with sqlite3.connect(tmp_path / "message.db") as conn:
        conn.execute(f"CREATE TABLE {table}(local_id INTEGER PRIMARY KEY, create_time INTEGER, "
                     "local_type INTEGER, message_content TEXT)")
        conn.execute(f"INSERT INTO {table} VALUES (1, 10, 34359738417, ?)", (xml,))
    result = chat.flatten_chat_messages(SimpleNamespace(base_url="http://test/"),
        chat.FlattenQuery(account="acc", usernames=["alice"], render_type="emoji"))
    message, = result["messages"]
    assert message["renderType"] == "emoji" and message["emojiMd5"] == digest
    assert "/api/chat/media/emoji?" in message["emojiUrl"]
    assert not media_helpers._valid_emoji_image(data, "image/gif", "0" * 32)
    calls = []
    monkeypatch.setattr(media_helpers, "_download_http_bytes", lambda u: calls.append(u) or data)
    for _ in range(2):
        response = asyncio.run(chat_media.get_chat_emoji(digest, "acc", "alice"))
        assert response.media_type == "image/gif" and response.body == data
    assert calls == [url.decode()]


def test_flatten_pages(tmp_path, monkeypatch):
    monkeypatch.setattr(chat, "_resolve_account_dir", lambda _: tmp_path)
    for db in ("message.db", "message_1.db"):
        with sqlite3.connect(tmp_path / db) as conn:
            conn.execute("CREATE TABLE Name2Id(user_name TEXT)")
            conn.execute("INSERT INTO Name2Id VALUES ('alice')")
            for user in ("alice", "bob@chatroom", "excluded"):
                table = "Msg_" + hashlib.md5(user.encode()).hexdigest()
                conn.execute(f"CREATE TABLE {table}(local_id INTEGER PRIMARY KEY, create_time INTEGER, "
                             "local_type INTEGER, real_sender_id INTEGER, message_content TEXT)")
                conn.executemany(f"INSERT INTO {table} VALUES (NULL, ?, 1, 1, ?)",
                                 [(t, user) for t in (9, 10, 10, 11, 12)])
    cursor = None
    result = []
    for _ in range(6):
        query = chat.FlattenQuery(account="acc", usernames=["bob@chatroom", "alice", "alice"],
                                  start=10, end=12, cursor=cursor, limit=3)
        page = chat.flatten_chat_messages(SimpleNamespace(base_url="http://test/"), query)
        result.extend(page["messages"])
        cursor = page["nextCursor"]
        if cursor is None:
            break
    assert cursor is None
    assert [m["createTime"] for m in result] == [10] * 8 + [11] * 4
    assert len({m["id"] for m in result}) == 12
    assert {m["username"] for m in result} == {"alice", "bob@chatroom"}
    assert result[0]["content"] == "alice"


@pytest.mark.parametrize("users,start,end", [([], None, None), (["a"], 2, 1)])
def test_invalid_flatten(users, start, end):
    with pytest.raises(HTTPException) as exc:
        chat.flatten_chat_messages(None, chat.FlattenQuery(account="acc", usernames=users, start=start, end=end))
    assert exc.value.status_code == 400


def test_flatten_filter_across_batches(tmp_path, monkeypatch):
    monkeypatch.setattr(chat, "_resolve_account_dir", lambda _: tmp_path)
    table = "Msg_" + hashlib.md5(b"alice").hexdigest()
    with sqlite3.connect(tmp_path / "message.db") as conn:
        conn.execute(f"CREATE TABLE {table}(local_id INTEGER PRIMARY KEY, create_time INTEGER, "
                     "local_type INTEGER, message_content TEXT)")
        conn.executemany(f"INSERT INTO {table} VALUES (NULL, ?, ?, ?)", [
            (9, 1, "outside"), (10, 1, "skip"), (11, 1, "Find ME"), (12, 3, ""), (13, 34, "")
        ])

    def read(**kwargs):
        return chat.flatten_chat_messages(SimpleNamespace(base_url="http://test/"),
            chat.FlattenQuery(account="a", usernames=["alice"], start=10, **kwargs))

    first = read(keyword="find", limit=1)
    assert first["messages"] == [] and first["nextCursor"]
    second = read(keyword="find", cursor=first["nextCursor"])
    assert [m["content"] for m in second["messages"]] == ["Find ME"]
    assert [m["createTime"] for m in read(render_type="media")["messages"]] == [12]
    assert [m["createTime"] for m in read(render_type="voice")["messages"]] == [13]
    assert not read(render_type="voice", end=13)["messages"]

@pytest.mark.parametrize('kind,body,label,name,detail', [
    (37, """<msg fromnickname="小明" content="I'm here & 你好" ticket="private"><brandlist/></msg>""",
     "好友验证", "小明", "I'm here & 你好"),
    (42, '<msg username="wxid_example" nickname="小红" alias="hong" ticket="private"/>',
     "个人名片", "小红", "hong"),
    (42, '<msg username="gh_example" nickname="日报" certinfo="认证机构" />',
     "公众号名片", "日报", "认证机构"),
    (66, '<msg nickname="小王" openimdesc="公司" />', "企业微信名片", "小王", "公司")
])
def test_contact_messages(tmp_path, monkeypatch, kind, body, label, name, detail):
    from wechat_decrypt_tool.chat_helpers import _build_latest_message_preview
    from wechat_decrypt_tool.chat_export_service import _Row, _parse_message_for_export
    monkeypatch.setattr(chat, "_resolve_account_dir", lambda _: tmp_path)
    table = "Msg_" + hashlib.md5(b"alice").hexdigest()
    with sqlite3.connect(tmp_path / "message.db") as conn:
        conn.execute(f"CREATE TABLE {table}(local_id INTEGER PRIMARY KEY, create_time INTEGER, "
                     "local_type INTEGER, message_content TEXT)")
        conn.execute(f"INSERT INTO {table} VALUES (1,10,?,?)", (kind, body))
        conn.execute(f"INSERT INTO {table} VALUES (2,11,73014455032,NULL)")
    page = chat.flatten_chat_messages(SimpleNamespace(base_url="http://test/"),
        chat.FlattenQuery(account="acc", usernames=["alice"]))
    msg, empty = page["messages"]
    expected = f"[{label}] {name} {detail}"
    assert msg["content"] == expected
    assert msg["contactCard"]["detail"] == detail
    assert empty["renderType"] == "system" and "本地无正文" in empty["content"]
    assert _build_latest_message_preview("alice", kind, body, False) == expected
    row = _Row("message", table, 1, 0, kind, 1, 10, body, "alice", False)
    exported = _parse_message_for_export(row=row, conv_username="alice", is_group=False,
                                         resource_conn=None, resource_chat_id=None)
    assert exported["content"] == expected
