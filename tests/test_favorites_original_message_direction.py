import hashlib
import sqlite3
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


from wechat_decrypt_tool.routers import favorites as favorites_router


SELF = "wxid_me"
PEER = "friend_user"


def _msg_row(server_id: int, real_sender_id: int) -> dict:
    return {
        "local_id": server_id,
        "server_id": server_id,
        "local_type": 1,
        "sort_seq": server_id,
        "real_sender_id": real_sender_id,
        "create_time": 1700000000,
        "message_content": "hello",
        "compress_content": None,
    }


class TestFavoritesOriginalMessageDirection(unittest.TestCase):
    """Regression for issue #86: exported favorite records had isSent always false."""

    def _build_message_db(self, account_dir: Path, *, with_name2id: bool, rows: list[dict]) -> str:
        table = f"msg_{hashlib.md5(PEER.encode('utf-8')).hexdigest()}"
        db_path = account_dir / "message_0.db"
        conn = sqlite3.connect(str(db_path))
        conn.execute(
            f"CREATE TABLE {table} ("
            "local_id INTEGER, server_id INTEGER, local_type INTEGER, sort_seq INTEGER, "
            "real_sender_id INTEGER, create_time INTEGER, message_content TEXT, compress_content BLOB)"
        )
        if with_name2id:
            conn.execute("CREATE TABLE Name2Id (user_name TEXT)")
            conn.execute("INSERT INTO Name2Id(rowid, user_name) VALUES (?, ?)", (5, SELF))
            conn.execute("INSERT INTO Name2Id(rowid, user_name) VALUES (?, ?)", (7, PEER))
        for row in rows:
            conn.execute(
                f"INSERT INTO {table} "
                "(local_id, server_id, local_type, sort_seq, real_sender_id, create_time, message_content, compress_content) "
                "VALUES (:local_id, :server_id, :local_type, :sort_seq, :real_sender_id, :create_time, :message_content, :compress_content)",
                row,
            )
        conn.commit()
        conn.close()
        return table

    def _attach(self, *, items, with_name2id: bool, rows: list[dict]) -> None:
        with TemporaryDirectory() as td:
            account_dir = Path(td) / SELF
            account_dir.mkdir(parents=True)
            self._build_message_db(account_dir, with_name2id=with_name2id, rows=rows)
            ctx = SimpleNamespace(account_dir=account_dir)
            with patch.object(
                favorites_router,
                "_postprocess_full_messages",
                lambda **kwargs: None,
            ):
                favorites_router._attach_original_messages(
                    ctx=ctx,
                    items=items,
                    base_url="http://127.0.0.1:10392",
                )

    def test_sent_and_received_directions_survive_export(self):
        items = [
            {"conversationUsername": PEER, "sourceId": 101},
            {"conversationUsername": PEER, "sourceId": 102},
        ]
        rows = [_msg_row(101, 5), _msg_row(102, 7)]

        self._attach(items=items, with_name2id=True, rows=rows)

        mine = items[0].get("originalMessage")
        theirs = items[1].get("originalMessage")
        self.assertIsNotNone(mine)
        self.assertIsNotNone(theirs)
        self.assertTrue(mine["isSent"])
        self.assertFalse(theirs["isSent"])
        self.assertEqual(mine["senderUsername"], SELF)
        self.assertEqual(theirs["senderUsername"], PEER)

    def test_join_failure_falls_back_to_plain_select(self):
        items = [{"conversationUsername": PEER, "sourceId": 101}]
        rows = [_msg_row(101, 5)]

        # No Name2Id table: the joined query fails and the loader degrades to a plain
        # select. Without the self rowid the direction stays unknown/false, but the row
        # must still be attached.
        self._attach(items=items, with_name2id=False, rows=rows)

        message = items[0].get("originalMessage")
        self.assertIsNotNone(message)
        self.assertFalse(message["isSent"])


if __name__ == "__main__":
    unittest.main()
