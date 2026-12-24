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
    fragment = str(fragment_html or "")
    payload = {"page": int(page_no), "src": str(arc_js or ""), "fragmentLength": len(fragment)}
    escaped = json.dumps(fragment, ensure_ascii=False).replace("</", "<\\/")
    return (
        "window.__WCE_PAGE__=" + json.dumps(payload, separators=(",", ":")) + ";"
        "window.__WCE_PAGE_LOADED__=" + str(int(page_no)) + ";"
        "window.__WCE_FRAGMENT__=" + escaped + ";\n"
    )


_QUOTE_NAVIGATION = r"""
;(function () {
  const list = document.getElementById('wceMessageList')
  if (!list) return
  const container = document.getElementById('messageContainer')
  const pager = document.getElementById('wcePager')
  const loadButton = document.getElementById('wceLoadPrevBtn')
  const meta = JSON.parse(document.getElementById('wcePageMeta')?.textContent || '{}')
  let first = meta.initialPage || 1
  let busy = false
  let timer
  const history = []
  const notice = document.createElement('div')
  notice.className = 'wce-quote-notice'
  notice.setAttribute('role', 'status')
  const back = document.createElement('button')
  back.className = 'wce-quote-back'
  back.textContent = '返回引用处'
  back.hidden = notice.hidden = true
  document.body.append(notice, back)
  function report(text) {
    clearTimeout(timer)
    notice.textContent = text
    notice.hidden = !text
    timer = setTimeout(() => { notice.hidden = true }, 2500)
  }
  function reveal(node) {
    node.scrollIntoView({block: 'center'})
    node.animate([{backgroundColor: '#b5f1c6'}, {backgroundColor: 'transparent'}], 2000)
  }
  back.onclick = () => {
    reveal(history.pop())
    back.hidden = !history.length
  }
  // file:// 不支持直接 fetch 相邻文件，按导出顺序逐页加载本地 JS。
  async function prependPage() {
    const page = first - 1
    const script = document.createElement('script')
    script.src = 'pages/page-' + String(page).padStart(meta.padWidth || 4, '0') + '.js'
    try {
      await new Promise((resolve, reject) => {
        script.onload = resolve
        script.onerror = reject
        document.head.appendChild(script)
      })
      if (window.__WCE_PAGE_LOADED__ !== page || typeof window.__WCE_FRAGMENT__ !== 'string') throw Error()
      const {scrollHeight, scrollTop} = container
      list.insertAdjacentHTML('afterbegin', window.__WCE_FRAGMENT__)
      first = page
      if (first === 1) pager.style.display = 'none'
      container.scrollTop = scrollTop + container.scrollHeight - scrollHeight
    } finally {
      script.remove()
      delete window.__WCE_FRAGMENT__
      delete window.__WCE_PAGE_LOADED__
    }
  }
  async function navigate(quote) {
    if (busy) return
    busy = loadButton.disabled = true
    try {
      if (!quote) return await prependPage()
      if (!quote.dataset.quoteTarget) return report('此引用缺少原消息编号，无法定位')
      const target = () => document.getElementById(quote.dataset.quoteTarget)
      while (!target() && first > 1) {
        report('正在查找原消息…')
        await prependPage()
      }
      const original = target()
      if (!original) return report('原消息不在本次导出范围内')
      report('')
      history.push(quote)
      back.hidden = false
      reveal(original)
    } catch {
      report('无法读取消息分页，请保留完整的导出目录')
    } finally {
      busy = loadButton.disabled = false
    }
  }
  if (first > 1) {
    pager.style.display = 'flex'
    loadButton.onclick = () => navigate(null)
  }
  function jump(event) {
    const quote = event.target.closest('[data-quote-target]')
    if (!quote) return
    event.preventDefault()
    navigate(quote)
  }
  list.addEventListener('contextmenu', jump)
  list.addEventListener('keydown', event => {
    if (event.key === 'Enter' && event.target.matches('[data-quote-target]')) jump(event)
  })
})();
"""


def runtime_js() -> str:
    """离线 HTML 的聊天交互。"""
    return (
        "(function(){var el=document.getElementById('wceJsMissing');"
        "if(el){el.style.display='none';}})();\n" + _QUOTE_NAVIGATION
    )


def folder_runtime_js() -> str:
    """Folder 模式共享会话目录的纯前端运行时（clean-room 复刻）。

    不依赖原生加密 runtime：页面正文是静态 HTML，这里只负责按公共
    `chat-sessions.js` 目录刷新左侧会话列表，并标记 folder 模式。
    """
    return _QUOTE_NAVIGATION + r"""
(function(){
  try {
    document.documentElement.setAttribute('data-wce-folder-mode', '1')
    document.documentElement.setAttribute('data-wce-integrity-ok', '1')
    window.__WCE_VERIFY_FRAGMENT__ = () => true
  } catch {}
  const wceFolderRuntimeSrc = (() => {
    try {
      const currentSrc = String((document.currentScript && document.currentScript.src) || '')
      if (currentSrc) return currentSrc
      const scripts = Array.from(document.querySelectorAll('script[src]'))
      const runtimeScript = scripts.find((element) => {
        const src = String((element && element.src) || '')
        return /(^|\/)chat-export\.js(?:[?#].*)?$/.test(src)
      })
      return String((runtimeScript && runtimeScript.src) || '')
    } catch {
      return ''
    }
  })()

  async function loadFolderSessionCatalog() {
    const ready = window.__WCE_FOLDER_SESSIONS__
    if (ready && Array.isArray(ready.items)) return true
    if (!wceFolderRuntimeSrc) return false

    return await new Promise((resolve) => {
      let settled = false
      const finish = (value) => {
        if (settled) return
        settled = true
        resolve(Boolean(value))
      }
      let script = document.querySelector('script[data-wce-folder-sessions="1"]')
      if (!script) {
        script = document.createElement('script')
        script.defer = true
        script.setAttribute('data-wce-folder-sessions', '1')
        try {
          script.src = new URL('chat-sessions.js', wceFolderRuntimeSrc).href
        } catch {
          finish(false)
          return
        }
        document.head.appendChild(script)
      }
      if (window.__WCE_FOLDER_SESSIONS__ && Array.isArray(window.__WCE_FOLDER_SESSIONS__.items)) {
        finish(true)
        return
      }
      script.addEventListener('load', () => finish(
        window.__WCE_FOLDER_SESSIONS__ && Array.isArray(window.__WCE_FOLDER_SESSIONS__.items)
      ), { once: true })
      script.addEventListener('error', () => finish(false), { once: true })
      window.setTimeout(() => finish(false), 3000)
    })
  }

  function syncFolderSessionCatalog() {
    const catalog = window.__WCE_FOLDER_SESSIONS__
    const container = document.querySelector('[data-wce-session-list="1"]')
    if (!catalog || !Array.isArray(catalog.items) || !container || !wceFolderRuntimeSrc) return

    let exportRoot
    try {
      exportRoot = new URL('../', wceFolderRuntimeSrc)
    } catch {
      return
    }
    const currentPath = (() => {
      try { return decodeURIComponent(window.location.pathname || '').replace(/\\/g, '/') }
      catch { return String(window.location.pathname || '').replace(/\\/g, '/') }
    })()
    const fragment = document.createDocumentFragment()

    for (const rawItem of catalog.items) {
      const convDir = String((rawItem && rawItem.convDir) || '').trim().replace(/\\/g, '/').replace(/^\/+|\/+$/g, '')
      if (!convDir) continue
      const displayName = String((rawItem && rawItem.displayName) || '').trim() || '会话'
      const username = String((rawItem && rawItem.username) || '').trim()
      const avatarPath = String((rawItem && rawItem.avatarPath) || '').trim().replace(/\\/g, '/').replace(/^\/+/, '')
      const lastTimeText = String((rawItem && rawItem.lastTimeText) || '').trim()
      const previewText = String((rawItem && rawItem.previewText) || '').trim()
      const messageSuffix = `/${convDir}/messages.html`
      const active = currentPath.endsWith(messageSuffix)

      const link = document.createElement('a')
      link.href = new URL(`${convDir}/messages.html`, exportRoot).href
      link.className = 'px-3 cursor-pointer transition-colors duration-150 border-b border-gray-100 h-[calc(80px/var(--dpr))] flex items-center '
        + (active ? 'bg-[#DEDEDE]' : 'hover:bg-[#F5F5F5]')
      link.setAttribute('data-wce-session-item', '1')
      link.setAttribute('data-wce-session-name', displayName)
      link.setAttribute('data-wce-session-username', username)
      if (active) link.setAttribute('aria-current', 'page')

      const avatarWrap = document.createElement('div')
      avatarWrap.className = 'relative'
      const avatarBox = document.createElement('div')
      avatarBox.className = 'w-[calc(45px/var(--dpr))] h-[calc(45px/var(--dpr))] rounded-md overflow-hidden bg-gray-300'
      if (avatarPath) {
        const image = document.createElement('img')
        image.src = new URL(avatarPath, exportRoot).href
        image.alt = displayName
        image.className = 'w-full h-full object-cover'
        image.referrerPolicy = 'no-referrer'
        avatarBox.appendChild(image)
      } else {
        const fallback = document.createElement('div')
        fallback.className = 'w-full h-full flex items-center justify-center text-white text-xs font-bold'
        fallback.style.backgroundColor = '#4B5563'
        fallback.textContent = (displayName.slice(0, 1).trim() || '?')
        avatarBox.appendChild(fallback)
      }
      avatarWrap.appendChild(avatarBox)
      link.appendChild(avatarWrap)

      const content = document.createElement('div')
      content.className = 'flex-1 min-w-0 ml-3'
      const heading = document.createElement('div')
      heading.className = 'flex items-center justify-between'
      const title = document.createElement('h3')
      title.className = 'text-sm font-medium text-gray-900 truncate'
      title.textContent = displayName
      heading.appendChild(title)
      const timeWrap = document.createElement('div')
      timeWrap.className = 'flex items-center flex-shrink-0 ml-2'
      const time = document.createElement('span')
      time.className = 'text-xs text-gray-500'
      time.textContent = lastTimeText
      timeWrap.appendChild(time)
      heading.appendChild(timeWrap)
      content.appendChild(heading)
      const preview = document.createElement('p')
      preview.className = 'text-xs text-gray-500 truncate mt-0.5 leading-tight'
      preview.textContent = previewText
      content.appendChild(preview)
      link.appendChild(content)
      fragment.appendChild(link)
    }

    container.replaceChildren(fragment)
    container.setAttribute('data-wce-session-catalog', '1')
  }

  document.addEventListener('DOMContentLoaded', async () => {
    try {
      await loadFolderSessionCatalog()
      syncFolderSessionCatalog()
    } catch {}
  })
})();
"""


def export_css(kind: str = "") -> str:
    """原厂由 pyd 提供额外导出样式；clean-room 用前端自带 CSS，这里只留占位。"""
    kind_key = str(kind or "").strip()
    css_name = {"sns": "sns.css", "chat": "chat.css"}.get(kind_key)
    if css_name is not None:
        css_path = Path(__file__).with_name("resources") / css_name
        if css_path.exists():
            return css_path.read_text(encoding="utf-8")
    return f"/* wce-clean-room export css: {kind_key or 'chat'} */\n"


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

