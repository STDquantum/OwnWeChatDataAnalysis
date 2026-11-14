from __future__ import annotations

import base64
import sqlite3
import struct
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager, nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import pytest
from fastapi import HTTPException
from starlette.requests import Request


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from wechat_decrypt_tool import chat_export_service, native_core_broker, native_core_export
from wechat_decrypt_tool.export_integrity import IntegrityZipWriter, write_zip_integrity_sidecars
from wechat_decrypt_tool.native_core_client import (
    NativeCoreComponentMissingError,
    NativeCorePolicyError,
    NativeCoreProtocolError,
    NativeCoreStatus,
)
from wechat_decrypt_tool.native_core_export import NativeSealedExportResult
from wechat_decrypt_tool.routers import account_archive_export, chat_contacts, record_export


def _request(path: str) -> Request:
    return Request(
        {
            "type": "http",
            "method": "POST",
            "scheme": "http",
            "server": ("testserver", 80),
            "path": path,
            "headers": [],
        }
    )




def _fake_native_seal(export_id: str) -> NativeSealedExportResult:
    return NativeSealedExportResult(
        export_id=export_id,
        manifest_size=2,
        manifest_sha256="0" * 64,
        seal_format="WES1",
        envelope=b"WES1\x01\x00test-envelope",
    )




class _FakeExportClient:
    def __init__(self, *, envelope: bytes = b"WES1-envelope") -> None:
        self.envelope = envelope

    def seal_export_manifest(self, export_id: str, manifest: bytes) -> bytes:
        assert export_id
        assert manifest
        return self.envelope



@contextmanager
def _background_database_operation(database_root):
    acquired = Event()
    release = Event()

    def read_database():
        with native_core_broker.managed_native_core_operation(database_root=database_root):
            acquired.set()
            assert release.wait(10), "后台数据库操作未收到释放信号"

    # 用事件固定并发时序，避免依赖随机轮询间隔碰撞。
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(read_database)
        try:
            assert acquired.wait(10), "后台数据库操作未取得租约"
            yield
        finally:
            release.set()
            future.result(timeout=10)


@pytest.fixture
def database_broker(tmp_path, monkeypatch):
    # 只替换进程和 native ABI，保留真实的 broker 租约与 ZIP 签名调用链。
    process = Mock()
    process.poll.return_value = None
    monkeypatch.setattr(native_core_broker, "_process", process)
    monkeypatch.setattr(native_core_broker, "_owned_endpoint", "database-endpoint")
    monkeypatch.setattr(native_core_broker, "_owned_database_roots", (tmp_path,))
    monkeypatch.setattr(native_core_broker, "_owned_database_disabled", False)
    monkeypatch.setattr(native_core_broker, "_active_operations", 0)
    return process


@pytest.mark.parametrize("active_database_operation", [False, True])
def test_zip_seal_reuses_database_broker(
    tmp_path, monkeypatch, database_broker, active_database_operation
):
    process = database_broker
    monkeypatch.setattr(native_core_export, "get_native_core_client", lambda: _FakeExportClient())
    target = tmp_path / "export.zip"
    operation = (
        _background_database_operation(tmp_path)
        if active_database_operation else nullcontext()
    )
    with operation:
        with zipfile.ZipFile(target, "w") as raw:
            writer = IntegrityZipWriter(raw)
            writer.writestr("messages.txt", "\n".join(["测试消息"] * 87))
            sealed = write_zip_integrity_sidecars(writer, "busy-regression")
        assert native_core_broker._active_operations == int(active_database_operation)
        assert native_core_broker._process is process
        assert not native_core_broker._owned_database_disabled
        assert sealed["authoritativeSealFormat"] == "WES1"
        # 签名异常也必须释放本次租约，不能吞掉错误或误释放数据库操作。
        with patch.object(_FakeExportClient, "seal_export_manifest", side_effect=RuntimeError("seal failed")):
            with pytest.raises(RuntimeError, match="seal failed"):
                native_core_export.seal_export_manifest("failed-seal", b"{}")
        assert native_core_broker._active_operations == int(active_database_operation)
        process.terminate.assert_not_called()
    assert native_core_broker._active_operations == 0
    with zipfile.ZipFile(target) as archive:
        assert archive.read("_integrity/signature.wes") == b"WES1-envelope"
        assert len(archive.read("messages.txt").decode().splitlines()) == 87




def test_required_mode_never_falls_back_when_native_export_is_missing() -> None:
    with patch.object(
        native_core_export,
        "managed_native_core_operation",
        side_effect=NativeCoreComponentMissingError("missing"),
    ):
        with pytest.raises(NativeCoreComponentMissingError):
            native_core_export.seal_export_manifest("required", b"{}")


def test_required_mode_propagates_native_export_policy_failures() -> None:
    denied = NativeCorePolicyError(
        "denied",
        status=int(NativeCoreStatus.FEATURE_DENIED),
    )
    with (
        patch.object(native_core_export, "managed_native_core_operation", return_value=nullcontext()),
        patch.object(native_core_export, "get_native_core_client", return_value=_FakeExportClient()),
        patch.object(_FakeExportClient, "seal_export_manifest", side_effect=denied),
    ):
        with pytest.raises(NativeCorePolicyError):
            native_core_export.seal_export_manifest("required-policy", b"{}")


@pytest.mark.parametrize("seal_format", ["WES1", "WES2"])
def test_seal_manifest_reports_native_envelope_format(seal_format: str) -> None:
    envelope = seal_format.encode("ascii") + b"-envelope"
    with (
        patch.object(
            native_core_export,
            "managed_native_core_operation",
            return_value=nullcontext(),
        ),
        patch.object(
            native_core_export,
            "get_native_core_client",
            return_value=_FakeExportClient(envelope=envelope),
        ),
    ):
        result = native_core_export.seal_export_manifest("native-format", b"{}")

    assert result.seal_format == seal_format
    assert result.envelope == envelope


def test_seal_manifest_rejects_unknown_native_envelope_format() -> None:
    with (
        patch.object(
            native_core_export,
            "managed_native_core_operation",
            return_value=nullcontext(),
        ),
        patch.object(
            native_core_export,
            "get_native_core_client",
            return_value=_FakeExportClient(envelope=b"BAD1-envelope"),
        ),
        pytest.raises(NativeCoreProtocolError, match="invalid WES1/WES2 envelope"),
    ):
        native_core_export.seal_export_manifest("invalid-format", b"{}")


def test_seal_manifest_refreshes_license_required_and_retries_once() -> None:
    client = Mock()
    denied = NativeCorePolicyError(
        "license required",
        status=int(NativeCoreStatus.LICENSE_REQUIRED),
    )
    envelope = b"WES1-refreshed"
    client.seal_export_manifest.side_effect = [denied, envelope]

    with patch(
        "wechat_decrypt_tool.native_core_lease.refresh_native_core_lease"
    ) as refresh:
        result = native_core_export._seal_export_manifest(
            client,
            export_id="refresh-export",
            manifest=b"{}",
        )

    assert result == envelope
    assert client.seal_export_manifest.call_args_list == [
        call("refresh-export", b"{}"),
        call("refresh-export", b"{}"),
    ]
    refresh.assert_called_once_with(client, native_core_export.NativeCoreFeature.EXPORT)


def test_seal_manifest_refresh_failure_preserves_original_policy_error() -> None:
    client = Mock()
    denied = NativeCorePolicyError(
        "license required",
        status=int(NativeCoreStatus.LICENSE_REQUIRED),
    )
    refresh_error = RuntimeError("license service unavailable")
    client.seal_export_manifest.side_effect = denied

    with (
        patch(
            "wechat_decrypt_tool.native_core_lease.refresh_native_core_lease",
            side_effect=refresh_error,
        ) as refresh,
        pytest.raises(NativeCorePolicyError) as caught,
    ):
        native_core_export._seal_export_manifest(
            client,
            export_id="refresh-failed",
            manifest=b"{}",
        )

    assert caught.value is denied
    assert caught.value.__cause__ is refresh_error
    assert client.seal_export_manifest.call_count == 1
    refresh.assert_called_once_with(client, native_core_export.NativeCoreFeature.EXPORT)


def test_seal_manifest_non_refreshable_policy_error_does_not_refresh() -> None:
    client = Mock()
    denied = NativeCorePolicyError(
        "tamper detected",
        status=int(NativeCoreStatus.TAMPER_DETECTED),
    )
    client.seal_export_manifest.side_effect = denied

    with (
        patch(
            "wechat_decrypt_tool.native_core_lease.refresh_native_core_lease"
        ) as refresh,
        pytest.raises(NativeCorePolicyError) as caught,
    ):
        native_core_export._seal_export_manifest(
            client,
            export_id="tampered-export",
            manifest=b"{}",
        )

    assert caught.value is denied
    assert client.seal_export_manifest.call_count == 1
    refresh.assert_not_called()


def test_seal_manifest_invalid_lease_preserves_verify_stage_without_refresh() -> None:
    client = Mock()
    denied = NativeCorePolicyError(
        "wechatdb native verify export seal failed: invalid lease (-6)",
        status=int(NativeCoreStatus.LEASE_INVALID),
    )
    client.seal_export_manifest.side_effect = denied

    with (
        patch(
            "wechat_decrypt_tool.native_core_lease.refresh_native_core_lease"
        ) as refresh,
        pytest.raises(NativeCorePolicyError) as caught,
    ):
        native_core_export._seal_export_manifest(
            client,
            export_id="invalid-lease-export",
            manifest=b"{}",
        )

    assert caught.value is denied
    assert str(caught.value) == (
        "wechatdb native verify export seal failed: invalid lease (-6)"
    )
    assert client.seal_export_manifest.call_count == 1
    refresh.assert_not_called()


@pytest.mark.parametrize("seal_format", ["WES1", "WES2"])
def test_zip_export_contains_raw_native_authoritative_sidecar(
    seal_format: str,
) -> None:
    envelope = seal_format.encode("ascii") + b"\x01\x00signed-envelope"
    native_result = NativeSealedExportResult(
        export_id="zip-native-seal",
        manifest_size=2,
        manifest_sha256="0" * 64,
        seal_format=seal_format,
        envelope=envelope,
    )
    with TemporaryDirectory() as td, patch(
        "wechat_decrypt_tool.export_integrity.seal_export_manifest",
        return_value=native_result,
    ):
        target = Path(td) / "export.zip"
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as raw:
            writer = IntegrityZipWriter(raw)
            writer.writestr("data.json", "{}")
            sealed = write_zip_integrity_sidecars(writer, "zip-native-seal")

        with zipfile.ZipFile(target) as archive:
            assert archive.read("_integrity/signature.wes") == envelope
            assert archive.read("_integrity/manifest.json")
        assert sealed["authoritativeSealFormat"] == seal_format


def test_browser_contacts_export_writes_native_wes1_response() -> None:
    source = (ROOT / "frontend" / "pages" / "contacts.vue").read_text(encoding="utf-8")
    assert "sealed.nativeManifestFileName" in source
    assert "sealed.nativeSignatureFileName" in source
    assert "exportContentFromBase64(sealed.nativeSignatureBase64)" in source
