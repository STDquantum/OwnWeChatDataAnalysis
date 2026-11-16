"""用真实 SQLite 分库验证月历 SQL、完整性以及超过旧扫描上限的历史记录。"""
import hashlib
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from wechat_decrypt_tool.routers import chat

USERNAME = "calendar_test@chatroom"
TABLE = "Msg_" + hashlib.md5(USERNAME.encode()).hexdigest()


def ts(value):
    return int(datetime.fromisoformat(value).timestamp())


def seed(path, times, column_type="INTEGER"):
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as conn:
        conn.execute(f'CREATE TABLE "{TABLE}" (local_id INTEGER PRIMARY KEY, create_time {column_type}, sort_seq INTEGER, message_content TEXT)')
        conn.executemany(f'INSERT INTO "{TABLE}" (create_time, sort_seq, message_content) VALUES (?, 0, ?)',
                         ((value, "测试正文" * 20) for value in times))
        conn.execute(f'CREATE INDEX calendar_time ON "{TABLE}" (create_time)')


@pytest.fixture
def calendar(tmp_path, monkeypatch):
    account = tmp_path / "acc"
    account.mkdir()
    storage = tmp_path / "db_storage"

    monkeypatch.setattr(chat, "_resolve_account_dir", lambda _: account)
    monkeypatch.setattr(chat, "_resolve_account_db_storage_dir", lambda _: storage)
    yield SimpleNamespace(account=account, storage=storage)


def query(year=2020, month=2, source="auto"):
    return chat.get_chat_message_daily_counts(USERNAME, year, month, account="acc", source=source)


@pytest.mark.parametrize("column_type", ["INTEGER", "TEXT"])
def test_decrypted_integer_and_text_timestamps(calendar, monkeypatch, column_type):
    seed(calendar.account / "message.db", map(ts, ["2020-01-31T23:59:59", "2020-02-01", "2020-02-29T23:59:59", "2020-03-01"]), column_type)
    seed(calendar.account / "message_1.db", [ts("2020-02-01")], column_type)
    statements = []
    real_connect = sqlite3.connect

    def traced_connect(*args, **kwargs):
        conn = real_connect(*args, **kwargs)
        conn.set_trace_callback(statements.append)
        return conn

    monkeypatch.setattr(chat.sqlite3, "connect", traced_connect)
    assert query(source="decrypted")["counts"] == {"2020-02-01": 2, "2020-02-29": 1}
    sql = next(statement for statement in statements if "GROUP BY" in statement)
    assert ("CAST(create_time" in sql) == (column_type == "TEXT")
    if column_type == "INTEGER":
        with real_connect(calendar.account / "message.db") as conn:
            assert any("SEARCH" in row[3] and "calendar_time" in row[3]
                       for row in conn.execute("EXPLAIN QUERY PLAN " + sql))


@pytest.mark.parametrize("failure", ["corrupt", "missing_column", "removed"])
def test_decrypted_shard_errors_are_not_swallowed(calendar, monkeypatch, failure):
    seed(calendar.account / "message.db", [ts("2020-02-01")])
    bad = calendar.account / "message_1.db"
    if failure == "corrupt":
        bad.write_bytes(b"invalid sqlite")
    elif failure == "missing_column":
        with sqlite3.connect(bad) as conn:
            conn.execute(f'CREATE TABLE "{TABLE}" (id INTEGER)')
    else:
        monkeypatch.setattr(chat, "_iter_message_db_paths", lambda _: [calendar.account / "message.db", bad])
    with pytest.raises(HTTPException) as error:
        query(source="decrypted")
    assert error.value.status_code == 503
    if failure == "removed":
        assert not bad.exists()
