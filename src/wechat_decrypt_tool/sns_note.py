"""WeChat note items and account-local, content-verified NoteCache files."""
import hashlib
import os
from functools import lru_cache
from pathlib import Path
from xml.etree.ElementTree import Element


def parse_note(node: Element) -> dict:
    items = []
    counts = {"image": 0, "video": 0}
    body_md5 = ""
    for index, row in enumerate(node.findall("datalist/dataitem")):
        fmt = (row.findtext("datafmt") or "").lower().lstrip(".")
        code = row.get("datatype")
        if code == "8" and fmt in ("htm", "html"):
            body_md5 = (row.findtext("fullmd5") or "").strip().lower()
            continue  # The layout document is not an inline attachment.
        kind = {"1": "text", "2": "image", "4": "video"}.get(code, "file")
        if kind == "text":
            items.append({"kind": kind, "text": row.findtext("datadesc") or ""})
            continue
        item = {"kind": kind, "format": fmt, "cacheIndex": index}
        for key in ("datasize", "thumbsize", "duration"):
            value = row.findtext(key) or ""
            item[key] = int(value) if value.isdecimal() and len(value) <= 18 else 0
        for key in ("fullmd5", "thumbfullmd5"):
            item[key] = (row.findtext(key) or "").strip().lower()
        if kind in counts:
            counts[kind] += 1
            item["label"] = ("图片" if kind == "image" else "视频") + f" {counts[kind]}"
            if kind == "video" and item["duration"]:
                item["label"] += f' · {item["duration"]} 秒'
        else:
            item["label"] = row.findtext("datatitle") or fmt or "附件"
        items.append(item)
    return {"items": items, "imageCount": counts["image"], "videoCount": counts["video"],
            "bodyMd5": body_md5}


@lru_cache(maxsize=4096)
def _identify(path: Path, size: int, modified_ns: int) -> tuple[str, str]:
    # Size and modification time invalidate the cached digest after a rewrite.
    with path.open("rb") as stream:
        head = stream.read(16)
        if head.startswith(b"\xff\xd8\xff"):
            mime = "image/jpeg"
        elif head.startswith(b"\x89PNG\r\n\x1a\n"):
            mime = "image/png"
        elif head.startswith(b"GIF8"):
            mime = "image/gif"
        elif head.startswith(b"RIFF") and head[8:12] == b"WEBP":
            mime = "image/webp"
        elif head[4:8] == b"ftyp":
            mime = "video/mp4"
        else:
            return "", ""
        stream.seek(0)
        return hashlib.file_digest(stream, "md5").hexdigest(), mime


def _small_preview(directory: Path, item: dict, body_md5: str) -> tuple[Path, str] | None:
    # WeChat crops previews and reuses the same numeric names across notes.
    # Only consider a recent write after a single, verified note body.
    index = item.get("cacheIndex")
    if not body_md5 or not isinstance(index, int):
        return None
    path = directory / f"{index}_t_sm"
    try:
        if path.is_symlink() or not path.is_file():
            return None
        stat = path.stat()
        bodies = [p for p in directory.glob("temp_*.htm") if not p.is_symlink()
                  and p.is_file() and 0 <= stat.st_mtime - p.stat().st_mtime <= 120]
        if len(bodies) != 1:
            return None
        with bodies[0].open("rb") as stream:
            if hashlib.file_digest(stream, "md5").hexdigest() != body_md5:
                return None
        _, mime = _identify(path, stat.st_size, stat.st_mtime_ns)
        if mime.startswith("image/"):
            return path, mime
    except OSError:
        return None
    return None


def _sns_note_thumbnail(root: Path, item: dict) -> tuple[Path, str] | None:
    # Monthly SNS storage keeps the uncropped JPEG even if NoteCache has
    # no small preview. An index is only unique within one note.
    index = item.get("cacheIndex")
    size, digest = item.get("thumbsize"), item.get("thumbfullmd5")
    if not isinstance(index, int) or not size or not digest:
        return None
    kind = "V" if item["kind"] == "video" else "Img"
    for path in (root / "cache").glob(f"????-??/Sns/Note/{kind}/*/{index}_t.dat"):
        try:
            if path.is_symlink() or not path.is_file():
                continue
            stat = path.stat()
            if stat.st_size != size:
                continue
            actual, mime = _identify(path, size, stat.st_mtime_ns)
            if actual == digest and mime.startswith("image/"):
                return path, mime
        except OSError:
            continue
    return None


def resolve_note_media(wxid_dir: Path | None, item: dict, *, thumbnail: bool = False,
                       body_md5: str = "") -> tuple[Path, str] | None:
    if not wxid_dir or item.get("kind") not in ("image", "video"):
        return None
    directory = Path(wxid_dir) / "business" / "favorite" / "temp" / "NoteCache"
    # File names vary between clients. Never trust a name or size alone.
    targets = [] if thumbnail else [(item["datasize"], item["fullmd5"], item["kind"])]
    if thumbnail or item["kind"] == "image":
        targets.append((item["thumbsize"], item["thumbfullmd5"], "image"))
    try:
        with os.scandir(directory) as files:
            candidates = [entry for entry in files if entry.is_file(follow_symlinks=False)]
    except OSError:
        candidates = []
    for size, digest, kind in targets:
        if not size or not digest:
            continue
        for entry in candidates:
            try:
                stat = entry.stat(follow_symlinks=False)
                if stat.st_size != size:
                    continue
                path = Path(entry.path)
                actual, mime = _identify(path, size, stat.st_mtime_ns)
                if actual == digest and mime.startswith(kind + "/"):
                    return path, mime
            except OSError:
                continue
    if thumbnail or item["kind"] == "image":
        return _sns_note_thumbnail(Path(wxid_dir), item) or _small_preview(directory, item, body_md5)
    return None
