import sqlite3
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


from wechat_decrypt_tool.routers import chat as chat_router


class _DummyRequest:
    base_url = "http://testserver/"


class TestChatSourceAuto(unittest.TestCase):
    def test_complete_local_group_nicknames_resolve_from_contact_db(self):
        with (
            patch.object(
                chat_router,
                "_load_group_nickname_map_from_contact_db",
                return_value={"wxid_sender": "Local group card"},
            ),
        ):
            result = chat_router._load_group_nickname_map(
                account_dir=Path("account"),
                contact_db_path=Path("contact.db"),
                chatroom_id="123@chatroom",
                sender_usernames=["wxid_sender"],
            )

        self.assertEqual(result, {"wxid_sender": "Local group card"})

    def test_message_list_group_nickname_map_uses_contact_db_only(self):
        with (
            patch.object(
                chat_router,
                "_load_group_nickname_map_from_contact_db",
                return_value={"wxid_known": "Local group card"},
            ),
        ):
            result = chat_router._load_group_nickname_map(
                account_dir=Path("account"),
                contact_db_path=Path("contact.db"),
                chatroom_id="123@chatroom",
                sender_usernames=["wxid_known", "wxid_missing"],
                allow_native_fallback=False,
            )

        self.assertEqual(result, {"wxid_known": "Local group card"})

    def test_sessions_decrypted_sort_uses_session_last_message_when_session_table_is_stale(self):
        with TemporaryDirectory() as td:
            account_dir = Path(td) / "acc"
            account_dir.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(account_dir / "session.db"))
            try:
                conn.execute(
                    """
                    CREATE TABLE SessionTable (
                        username TEXT,
                        unread_count INTEGER,
                        is_hidden INTEGER,
                        summary TEXT,
                        draft TEXT,
                        last_timestamp INTEGER,
                        sort_timestamp INTEGER,
                        last_msg_locald_id INTEGER,
                        last_msg_type INTEGER,
                        last_msg_sub_type INTEGER,
                        last_msg_sender TEXT,
                        last_sender_display_name TEXT
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE session_last_message (
                        username TEXT PRIMARY KEY,
                        sort_seq INTEGER NOT NULL DEFAULT 0,
                        local_id INTEGER NOT NULL DEFAULT 0,
                        create_time INTEGER NOT NULL DEFAULT 0,
                        local_type INTEGER NOT NULL DEFAULT 0,
                        sender_username TEXT NOT NULL DEFAULT '',
                        preview TEXT NOT NULL DEFAULT '',
                        db_stem TEXT NOT NULL DEFAULT '',
                        table_name TEXT NOT NULL DEFAULT '',
                        built_at INTEGER NOT NULL DEFAULT 0
                    )
                    """
                )
                # stale_session looks old in SessionTable, but its message-table cache is newest.
                conn.execute(
                    "INSERT INTO SessionTable VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    ("stale_session", 0, 0, "old summary", "", 1747000000, 1747000000, 1, 1, 0, "", ""),
                )
                conn.execute(
                    "INSERT INTO SessionTable VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    ("fresh_session", 0, 0, "fresh summary", "", 1750000000, 1750000000, 1, 1, 0, "", ""),
                )
                conn.execute(
                    "INSERT INTO session_last_message VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        "stale_session",
                        1783180000000,
                        9,
                        1783180000,
                        1,
                        "wxid_sender",
                        "july preview",
                        "message_0",
                        "Msg_demo",
                        1783180100,
                    ),
                )
                conn.commit()
            finally:
                conn.close()

            with (
                patch.object(chat_router, "_resolve_account_dir", return_value=account_dir),
                patch.object(chat_router, "_load_contact_rows", return_value={}),
                patch.object(chat_router, "_query_head_image_usernames", return_value=set()),
                patch.object(chat_router, "_avatar_url_unified", return_value="/avatar"),
            ):
                resp = chat_router.list_chat_sessions(
                    _DummyRequest(),
                    account="acc",
                    limit=1,
                    include_hidden=True,
                    include_official=True,
                    preview="session",
                    source="decrypted",
                )

        sessions = resp.get("sessions") or []
        self.assertEqual(resp.get("status"), "success")
        self.assertEqual(len(sessions), 1)
        self.assertEqual(sessions[0].get("username"), "stale_session")
        self.assertEqual(sessions[0].get("lastMessage"), "july preview")


if __name__ == "__main__":
    unittest.main()
