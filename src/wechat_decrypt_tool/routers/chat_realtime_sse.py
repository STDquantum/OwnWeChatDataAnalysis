"""Message-level realtime SSE stream (clean-room backend)."""

from __future__ import annotations

import asyncio
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from ..chat_helpers import _resolve_account_dir
from ..path_fix import PathFixRoute

router = APIRouter(route_class=PathFixRoute)

_DEFAULT_INTERVAL_MS = 5


@router.get(
    "/api/chat/realtime/messages",
    summary="实时接收聊天消息（SSE）",
)
async def stream_chat_realtime_messages(
    request: Request,
    account: Optional[str] = None,
    username: Optional[str] = None,
    interval_ms: int = _DEFAULT_INTERVAL_MS,
    since_local_id: int = 0,
    include_sent: bool = False,
):
    """Keep one connection open and emit complete newly received messages.

    The clean-room backend does not go through the native broker; the encrypted
    database's WAL increment is attached to the plaintext copy directly.
    """

    interval_ms = int(interval_ms)
    try:
        since_local_id = max(0, int(since_local_id or 0))
    except (TypeError, ValueError):
        since_local_id = 0

    account_dir = _resolve_account_dir(account)
    account_name = account_dir.name
    username_norm = str(username or "").strip() or None
    if since_local_id and not username_norm:
        raise HTTPException(status_code=400, detail="since_local_id requires username")
    if username_norm and since_local_id == 0:
        try:
            last_event_local_id = int(str(request.headers.get("last-event-id") or "").rsplit(":", 1)[-1])
        except (TypeError, ValueError):
            last_event_local_id = 0
        since_local_id = max(since_local_id, last_event_local_id)

    # clean-room 实时：不经过 native broker，直接把加密库的 WAL 增量贴到明文库
    from ..wce_free_realtime_service import ensure_engine, iter_events

    engine = await asyncio.to_thread(ensure_engine, account_dir)
    ready = {
        "type": "ready",
        "account": account_name,
        "backend": "wce_free",
        "intervalMs": interval_ms,
        "username": username_norm or "",
        "sinceLocalId": since_local_id,
    }
    return StreamingResponse(
        iter_events(
            engine,
            username=username_norm,
            since_local_id=since_local_id,
            ready_payload=ready,
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
    )
