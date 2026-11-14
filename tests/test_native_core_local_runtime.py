import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from wechat_decrypt_tool import native_core_local_runtime as local


def test_only_exact_source_build_and_binary_hashes_are_supported(tmp_path, monkeypatch):
    monkeypatch.setattr(local.sys, "platform", "win32")
    monkeypatch.setattr(local.sys, "frozen", False, raising=False)
    hashes = {}
    for name in ("wechatdb_client.dll", "wechatdb_broker.exe"):
        payload = name.encode()
        (tmp_path / name).write_bytes(payload)
        hashes[name] = hashlib.sha256(payload).hexdigest()
    monkeypatch.setattr(local, "_HASHES", hashes)
    manifest = {"buildId": local._BUILD_ID, "sourceRuntime": True, "developmentBuild": False}
    manifest_path = tmp_path / "wechatdb_native_build.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    client = tmp_path / "wechatdb_client.dll"
    assert local.is_supported(client)
    (tmp_path / "wechatdb_broker.exe").write_bytes(b"modified")
    assert not local.is_supported(client)
    (tmp_path / "wechatdb_broker.exe").write_bytes(b"wechatdb_broker.exe")
    manifest["buildId"] = "another-build"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    assert not local.is_supported(client)
    manifest["buildId"] = local._BUILD_ID
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    monkeypatch.setattr(local.sys, "frozen", True, raising=False)
    assert not local.is_supported(client)


def test_window_is_stable_and_supports_post_2038_timestamps(monkeypatch):
    monkeypatch.setattr(local, "_window", None)
    monkeypatch.setattr(local.time, "time", lambda: 1794500000)
    issued, expires = local.effective_window()
    assert expires - issued == 0x7fffffff
    monkeypatch.setattr(local.time, "time", lambda: 1800000000)
    assert local.effective_window() == (issued, expires)
    monkeypatch.setattr(local, "_window", None)
    monkeypatch.setattr(local.time, "time", lambda: 2147483640)
    assert local.effective_window()[1] > 0x7fffffff
