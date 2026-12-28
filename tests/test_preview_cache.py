import hashlib
import os
import sqlite3
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from wechat_decrypt_tool import session_last_message as previews


class PreviewCacheTest(unittest.TestCase):
    def test_voice_preview_uses_rounded_seconds(self):
        for ms, label in [('7320', '[语音 7秒]'), ('7500', '[语音 8秒]'),
                          ('300', '[语音 1秒]'), ('bad', '[语音]')]:
            xml = f'<msg><voicemsg voicelength="{ms}"/></msg>'
            self.assertEqual(previews._build_latest_message_preview('alice', 34, xml, False), label)

    def test_changed_shard_reveals_older_winner(self):
        with TemporaryDirectory() as folder, patch.dict(os.environ, {
            "WCE_DESKTOP_DEV": "1", "WECHAT_TOOL_DESKTOP_PROFILE": folder,
        }), patch.object(previews, "_snapshot_cache", {}):
            root = Path(folder).resolve()
            table = "Msg_" + hashlib.md5(b"alice").hexdigest()
            db = sqlite3.connect(root / "session.db")
            db.execute("CREATE TABLE SessionTable(username,is_hidden,summary,draft,sort_timestamp,last_timestamp)")
            db.execute("INSERT INTO SessionTable VALUES ('alice',0,'','',0,0)")
            db.commit()
            db.close()
            for n in (1, 2):
                db = sqlite3.connect(root / f"message_{n}.db")
                db.execute(f"CREATE TABLE {table}(local_id,local_type,sort_seq,create_time,message_content,compress_content)")
                db.execute(f"INSERT INTO {table} VALUES(1,1,?,?,?,NULL)", (n,n,str(n)))
                db.commit()
                db.close()

            def restart():
                previews._snapshot_cache.clear()
                return previews.load_snapshot_last_message_meta(root)["alice"]["create_time"]

            self.assertEqual(restart(), 2)
            (root / "message_2.db").unlink()
            with patch.object(sqlite3, "connect", wraps=sqlite3.connect) as connect:
                self.assertEqual(restart(), 1)
                self.assertEqual(connect.call_count, 1)  # session.db only
            previews._preview_path(str(root)).write_text("broken")
            self.assertEqual(restart(), 1)
