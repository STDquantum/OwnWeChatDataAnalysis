import hashlib
import os
import sqlite3
import sys
import zipfile
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from wechat_decrypt_tool import sns_export_service as export
from wechat_decrypt_tool.routers import sns
from wechat_decrypt_tool.sns_note import resolve_note_media


def test_note_timeline_cache_and_export(tmp_path, monkeypatch):
    account = tmp_path / "account"
    cache = account / "business/favorite/temp/NoteCache"
    cache.mkdir(parents=True)
    image = b"\xff\xd8\xff" + b"example"
    thumb = image + b"thumb"
    (cache / "unrelated").write_bytes(image[::-1])
    (cache / "thumb").write_bytes(thumb)
    xml = f"""<SnsDataItem><TimelineObject><contentDesc>配文</contentDesc>
      <ContentObject><type>26</type><title>标题</title><noteinfo><datalist>
      <dataitem datatype="8"><datafmt>.htm</datafmt></dataitem>
      <dataitem datatype="1"><datadesc>开头&lt;b&gt;</datadesc></dataitem>
      <dataitem datatype="2"><datasize>{len(image)}</datasize>
        <fullmd5>{hashlib.md5(image).hexdigest()}</fullmd5>
        <thumbsize>{len(thumb)}</thumbsize><thumbfullmd5>{hashlib.md5(thumb).hexdigest()}</thumbfullmd5>
        <cdndatakey>private_value</cdndatakey></dataitem>
      <dataitem datatype="4"><duration>18</duration>
        <thumbsize>{len(thumb)}</thumbsize><thumbfullmd5>{hashlib.md5(thumb).hexdigest()}</thumbfullmd5>
      </dataitem>
      <dataitem datatype="1"><datadesc>结尾</datadesc></dataitem>
      </datalist></noteinfo></ContentObject></TimelineObject></SnsDataItem>"""
    with sqlite3.connect(account / "sns.db") as db:
        db.execute("CREATE TABLE SnsTimeLine (tid INTEGER, user_name TEXT, content TEXT)")
        db.execute("INSERT INTO SnsTimeLine VALUES (-1, 'author', ?)", (xml,))
    monkeypatch.setattr(sns, "_resolve_account_dir", lambda _: account)
    for module in (sns, export):
        monkeypatch.setattr(module, "_resolve_account_wxid_dir", lambda _: account)
    post = sns.list_sns_timeline(account="account", source="decrypted", limit=10, offset=0)["timeline"][0]
    assert post["contentDesc"] == "配文" and post["title"] == "标题"
    assert [i["kind"] for i in post["note"]["items"]] == ["text", "image", "video", "text"]
    assert "private_value" not in str(post)
    assert sns.get_sns_note_media(2**64 - 1, 1).path == cache / "thumb"
    (cache / "original").write_bytes(image)
    assert sns.get_sns_note_media(2**64 - 1, 1).path == cache / "original"
    with pytest.raises(HTTPException) as exc:
        sns.get_sns_note_media(2**64 - 1, 2)
    assert exc.value.status_code == 404
    assert sns.get_sns_note_media(2**64 - 1, 2, thumbnail=True).path == cache / "thumb"

    job = export.ExportJob(export_id="notes", account="account", options={
        "scope": "all", "format": "html", "useCache": True, "outputDir": str(tmp_path),
    })
    with patch.object(export, "sync_sns_realtime_timeline_latest", return_value={"status": "noop"}):
        output = export.SnsExportManager()._run_job(job, account)
    with zipfile.ZipFile(output) as archive:
        page = archive.read("sns_author.html").decode()
        arc, poster = [name for name in archive.namelist() if name.startswith("media/notes/")]
        assert archive.read(arc) == image and archive.read(poster) == thumb
        assert page.index("开头&lt;b&gt;") < page.index(arc) < page.index(poster) < page.index("18 秒 · 仅缩略图") < page.index("结尾")
        assert "private_value" not in archive.read("sns_author.json").decode()


def test_small_preview_requires_matching_note_and_time(tmp_path):
    folder = tmp_path / "business/favorite/temp/NoteCache"
    folder.mkdir(parents=True)
    body = folder / "temp_123.htm"
    body.write_bytes(b"note")
    preview = folder / "8_t_sm"
    preview.write_bytes(b"\xff\xd8\xffpreview")
    item = {"kind": "video", "cacheIndex": 8, "thumbfullmd5": "", "thumbsize": 0}
    digest = hashlib.md5(b"note").hexdigest()
    assert resolve_note_media(tmp_path, item, thumbnail=True, body_md5=digest) == (preview, "image/jpeg")
    assert not resolve_note_media(tmp_path, item, thumbnail=True, body_md5="other")
    stamp = body.stat().st_mtime + 121
    os.utime(preview, (stamp, stamp))
    assert not resolve_note_media(tmp_path, item, thumbnail=True, body_md5=digest)


@pytest.mark.parametrize("kind,subdir", [("video", "V"), ("image", "Img")])
def test_monthly_sns_thumbnail_without_favorite_cache(tmp_path, kind, subdir):
    folder = tmp_path / "cache/2024-02/Sns/Note" / subdir / "note"
    folder.mkdir(parents=True)
    preview = folder / "17_t.dat"
    payload = b"\xff\xd8\xffpreview"
    item = {"kind": kind, "cacheIndex": 17, "thumbfullmd5": hashlib.md5(payload).hexdigest(),
            "thumbsize": len(payload), "fullmd5": "", "datasize": 0}
    preview.write_bytes(payload)
    assert resolve_note_media(tmp_path, item, thumbnail=kind == "video") == (preview, "image/jpeg")
    if kind == "video":
        assert resolve_note_media(tmp_path, item) is None
    assert resolve_note_media(tmp_path, dict(item, thumbfullmd5="0" * 32), thumbnail=True) is None
