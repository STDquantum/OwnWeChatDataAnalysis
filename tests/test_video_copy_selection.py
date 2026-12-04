import asyncio
import io
import sqlite3
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from wechat_decrypt_tool.chat_helpers import _decode_message_content
from wechat_decrypt_tool.media_helpers import MediaPathIndex, _HardlinkEntry, _resolve_hardlink_entry_path


def test_hardlink_video_prefers_recorded_size_across_roots(tmp_path):
    roots = [tmp_path / 'first', tmp_path / 'second', tmp_path / 'third']
    paths = [root / 'msg' / 'video' / '2026-08' / 'clip.mp4' for root in roots]
    for path, size in zip(paths, (10, 100, 120)):
        path.parent.mkdir(parents=True)
        path.write_bytes(b'x' * size)
    entry = _HardlinkEntry('clip.mp4', 100, 0, 0, 0, '2026-08')
    resolve = lambda: _resolve_hardlink_entry_path(kind='video', entry=entry, wxid_dir=roots[0], username=None, extra_roots=roots[1:])
    assert resolve() == paths[1]
    entry.file_size = 0
    assert resolve() == paths[2]


def test_index_prefers_larger_same_name_video_for_md5_and_file_id(tmp_path):
    paths = [tmp_path / name / ('a' * 32 + '.mp4') for name in ('first', 'second')]
    for path, size in zip(paths, (10, 100)):
        path.parent.mkdir()
        path.write_bytes(b'x' * size)
    index = MediaPathIndex(account_dir=tmp_path)
    for path in paths:
        index._register_kind_path('video', path, username='friend')
    assert index.resolve(kind='video', md5='a' * 32) == paths[1]
    assert index.resolve(kind='video', file_id='a' * 32, username='friend') == paths[1]


def test_concurrent_zstd_message_decoding():
    zstd = pytest.importorskip('zstandard')
    messages = [f'<msg>消息 {i}</msg>' for i in range(200)]
    compressed = [zstd.ZstdCompressor().compress(message.encode()) for message in messages]
    with ThreadPoolExecutor(max_workers=16) as pool:
        decoded = list(pool.map(lambda data: _decode_message_content(data, ''), compressed))
    assert decoded == messages


def test_preview_and_export_choose_same_video_across_roots_and_months(tmp_path, monkeypatch):
    from wechat_decrypt_tool import chat_export_service
    from wechat_decrypt_tool.routers import chat_media

    account = tmp_path / "account"
    wxid_dir = tmp_path / "wxid"
    db_storage = tmp_path / "db_storage"
    md5 = "a" * 32
    video_bytes = b"\x00\x00\x00\x18ftypmp42" + b"x" * 2048
    copies = [
        (wxid_dir / "msg/video/2026-11" / f"{md5}.mp4", video_bytes[:32]),
        (db_storage / "video/2026-11" / f"{md5}.mp4", video_bytes[:64]),
        (db_storage / "video/2026-10" / f"{md5}.mp4", video_bytes),
    ]
    for path, payload in copies:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
    monkeypatch.setattr(chat_media, "_resolve_account_dir", lambda _: account)
    for module in (chat_media, chat_export_service):
        monkeypatch.setattr(module, "_resolve_account_wxid_dir", lambda _: wxid_dir)
        monkeypatch.setattr(module, "_resolve_account_db_storage_dir", lambda _: db_storage)

    response = asyncio.run(chat_media.get_chat_video(md5=md5, account="account", username="friend"))
    assert Path(response.path) == copies[-1][0]

    media_index = MediaPathIndex(account_dir=account)
    media_index.wxid_dir = wxid_dir
    media_index.db_storage_dir = db_storage
    media_index._register_kind_path("video", copies[0][0])
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        path, added = chat_export_service._materialize_media(
            zf=archive, account_dir=account, conv_username="friend",
            kind="video", md5=md5, file_id="", media_written={},
            suggested_name="", media_index=media_index,
        )
        assert added
    with zipfile.ZipFile(buffer) as archive:
        assert archive.read(path) == video_bytes


def test_video_index_cache_roundtrip_rejects_previous_version(tmp_path):
    path = tmp_path / ('a' * 32 + '.mp4')
    path.write_bytes(b'video')
    index = MediaPathIndex(account_dir=tmp_path, media_kinds=['video'])
    index._register_kind_path('video', path, username='friend')
    index._persist()
    restored = MediaPathIndex(account_dir=tmp_path, media_kinds=['video'])
    assert restored._try_load_persisted()
    assert restored.resolve(kind='video', md5='a' * 32) == path
    assert restored.resolve(kind='video', file_id='a' * 32, username='friend') == path
    with sqlite3.connect(index._cache_db_path) as connection:
        connection.execute("UPDATE media_index_meta SET value = '4' WHERE key = 'version'")
    old = MediaPathIndex(account_dir=tmp_path, media_kinds=['video'])
    assert not old._try_load_persisted()


def test_video_lookup_aliases_and_root_cache_are_independent(tmp_path):
    from wechat_decrypt_tool.media_helpers import _resolve_video_path_from_weflow_index

    md5 = 'b' * 32
    first, second = tmp_path / 'first', tmp_path / 'second'
    small = first / 'video/2026-11' / f'{md5}.mp4'
    large = second / 'video/2026-10' / f'{md5}_raw.mp4'
    thumb = first / 'video/2026-11' / f'{md5}_thumb.jpg'
    for path, payload in ((small, b'x'), (large, b'xx'), (thumb, b'image')):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
    def resolve(token, extra=None, want_thumb=False):
        return _resolve_video_path_from_weflow_index(
            md5=token, wxid_dir=first, db_storage_dir=extra, want_thumb=want_thumb,
        )
    assert resolve(md5, second) == large
    assert resolve(md5) == small
    assert resolve(md5 + '_raw', second) == large
    assert resolve(md5, second, want_thumb=True) == thumb
