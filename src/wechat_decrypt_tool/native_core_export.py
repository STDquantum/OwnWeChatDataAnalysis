from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from .native_core_broker import managed_native_core_operation
from .native_core_client import NativeCoreClient, NativeCoreFeature, NativeCorePolicyError, NativeCoreProtocolError, NativeCoreStatus, get_native_core_client

_REFRESHABLE_POLICY_STATUSES = {int(NativeCoreStatus.LICENSE_REQUIRED), int(NativeCoreStatus.LEASE_EXPIRED), int(NativeCoreStatus.FEATURE_DENIED)}
_EXPORT_SEAL_FORMATS = {b"WES1": "WES1", b"WES2": "WES2"}


@dataclass(frozen=True)
class NativeSealedExportResult:
    export_id: str
    manifest_size: int
    manifest_sha256: str
    seal_format: str
    envelope: bytes = field(repr=False)



def _seal_export_manifest(
    client: NativeCoreClient,
    *,
    export_id: str,
    manifest: bytes,
) -> bytes:
    try:
        return client.seal_export_manifest(export_id, manifest)
    except NativeCorePolicyError as policy_error:
        if policy_error.status not in _REFRESHABLE_POLICY_STATUSES:
            raise
        try:
            from .native_core_lease import refresh_native_core_lease

            refresh_native_core_lease(client, NativeCoreFeature.EXPORT)
        except Exception as refresh_error:
            raise policy_error from refresh_error
        return client.seal_export_manifest(export_id, manifest)



def seal_export_manifest(
    export_id: str,
    manifest: bytes | bytearray | memoryview,
) -> NativeSealedExportResult:
    """Seal a canonical manifest with the mandatory native implementation."""

    payload = bytes(manifest)
    if not payload:
        raise ValueError("export manifest must not be empty")
    with managed_native_core_operation(prefer_export_only=True):
        envelope = _seal_export_manifest(
            get_native_core_client(),
            export_id=str(export_id or ""),
            manifest=payload,
        )
    seal_format = _EXPORT_SEAL_FORMATS.get(envelope[:4])
    if seal_format is None:
        raise NativeCoreProtocolError(
            "wechatdb native export returned an invalid WES1/WES2 envelope."
        )
    return NativeSealedExportResult(
        export_id=str(export_id or ""),
        manifest_size=len(payload),
        manifest_sha256=hashlib.sha256(payload).hexdigest(),
        seal_format=seal_format,
        envelope=envelope,
    )
