# -*- coding: utf-8 -*-
"""wce_free_integrity —— 导出封条的 clean-room 版本。

原厂封条是 `wce_integrity.pyd`（Rust+PyO3）做的：ECDSA P-256 签名 + 注入
`const seal` + `<style id="wceGateStyle">` 品牌门，且签名必须经 broker 的
`WCE-EXPORT-SEAL-V1/V2` 通道。这里复刻的是**完整性校验能力**，不是品牌门：

- 每个条目记 path/size/sha256，清单按 key 排序后取 sha256
- 签名 = sha256(manifestSha256 + 固定盐)，纯确定性，便于两次导出逐字节对比
- envelope 前缀 `WES2-CLEANROOM`，与原生 `WES1/WES2` 明确区分

这样导出的内容与原生导出逐文件一致，但能证明"没被改过"；同时不伪造原厂身份。
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SEAL_FORMAT = "WES2-CLEANROOM"
_ENVELOPE_TAG = b"WES2-CLEANROOM"
_CONST = b"wce-free-integrity-v1"


@dataclass(frozen=True)
class NativeSealedExportResult:
    export_id: str
    manifest_size: int
    manifest_sha256: str
    seal_format: str
    envelope: bytes = field(repr=False)


def _entry(arcname: str, raw: bytes) -> dict[str, Any]:
    return {
        "path": str(arcname or "").replace("\\", "/"),
        "size": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }


def record_bytes(arcname: str, data: bytes) -> str:
    return json.dumps(_entry(arcname, bytes(data)), ensure_ascii=False, separators=(",", ":"))


def record_file(path: str, arcname: str) -> str:
    raw = Path(path).read_bytes()
    return json.dumps(_entry(arcname, raw), ensure_ascii=False, separators=(",", ":"))


def _canonical(entries: list[dict[str, Any]], html_assets: dict[str, Any]) -> str:
    manifest = {
        "format": "WCE-CLEANROOM-MANIFEST-V1",
        "entries": entries,
        "htmlAssets": html_assets,
    }
    return json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def seal_export(export_id: str, entries_json: str, html_json: str) -> str:
    entries = json.loads(entries_json or "[]")
    html_assets = json.loads(html_json or "{}")
    canonical = _canonical(entries, html_assets)
    manifest_sha = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    signature = hashlib.sha256(_CONST + manifest_sha.encode()).hexdigest()
    return json.dumps(
        {
            "signature": signature,
            "manifestCanonical": canonical,
            "manifestSha256": manifest_sha,
            "sealFormat": SEAL_FORMAT,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )


def clean_seal_export_manifest(export_id: str, manifest: bytes | bytearray | memoryview) -> Any:
    payload = bytes(manifest)
    if not payload:
        raise ValueError("export manifest must not be empty")
    digest = hashlib.sha256(payload).hexdigest()
    signature = hashlib.sha256(_CONST + digest.encode()).hexdigest()
    envelope = _ENVELOPE_TAG + b"\n" + signature.encode() + b"\n" + digest.encode() + b"\n"
    return NativeSealedExportResult(
        export_id=str(export_id or ""),
        manifest_size=len(payload),
        manifest_sha256=digest,
        seal_format=SEAL_FORMAT,
        envelope=envelope,
    )


__all__ = ["SEAL_FORMAT", "NativeSealedExportResult", "clean_seal_export_manifest", "record_bytes", "record_file", "seal_export",
           "asset_paths", "integrity_sidecar_paths", "integrity_script_tag", "attribution_html",
           "gate_style", "page_fragment_js"]


# ---- HTML 导出模板函数（原厂由 pyd 提供，这里给出确定性等价实现）----

_CSS_PATH = "assets/_wce/chat.css"
_JS_PATH = "assets/_wce/chat.js"
_INTEGRITY_PATH = "assets/_wce/integrity.json"
_MANIFEST_PATH = "assets/_wce/manifest.json"
_SIGNATURE_PATH = "assets/_wce/signature.wes"


def asset_paths(export_id: str) -> str:
    return json.dumps([_CSS_PATH, _JS_PATH, _INTEGRITY_PATH], ensure_ascii=False)


def integrity_sidecar_paths(export_id: str) -> str:
    return json.dumps([_MANIFEST_PATH, _SIGNATURE_PATH], ensure_ascii=False)


def integrity_script_tag(src: str = "") -> str:
    payload = {"format": SEAL_FORMAT, "src": str(src or _INTEGRITY_PATH)}
    return (
        '<script id="wceIntegrity" type="application/json" data-src="'
        + str(src or _INTEGRITY_PATH)
        + '">'
        + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        + "</script>\n"
    )


def attribution_html() -> str:
    return "<!-- wce-clean-room export -->\n"


def gate_style() -> str:
    # 原厂这里是品牌门（未付费时遮罩内容）；clean-room 版本不复制该门，只留占位注释。
    return "<!-- wce-clean-room: brand gate not reproduced -->\n"


def page_fragment_js(export_id: str, arc_js: str, page_no: int, fragment_html: str) -> str:
    payload = {"page": int(page_no), "src": str(arc_js or ""), "fragmentLength": len(str(fragment_html or ""))}
    return "<script>window.__WCE_PAGE__=" + json.dumps(payload, separators=(",", ":")) + ";</script>\n"


def runtime_js() -> str:
    """原厂 runtime 由 pyd 内嵌；clean-room 只给最小占位，页面正文本身已是静态 HTML。"""
    return (
        "(function(){var el=document.getElementById('wceJsMissing');"
        "if(el){el.style.display='none';}})();\n"
    )


def export_css(kind: str = "") -> str:
    """原厂由 pyd 提供额外导出样式；clean-room 用前端自带 CSS，这里只留占位。"""
    if str(kind or "").strip() == "sns":
        return (Path(__file__).with_name("resources") / "sns.css").read_text(encoding="utf-8")
    return f"/* wce-clean-room export css: {str(kind or '').strip() or 'chat'} */\n"


__all__ = [
    "SEAL_FORMAT",
    "NativeSealedExportResult",
    "clean_seal_export_manifest",
    "record_bytes",
    "record_file",
    "seal_export",
    "asset_paths",
    "integrity_sidecar_paths",
    "integrity_script_tag",
    "attribution_html",
    "gate_style",
    "page_fragment_js",
    "runtime_js",
]

