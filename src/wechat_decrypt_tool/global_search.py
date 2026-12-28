"""One account's time-ordered, compact substring search snapshot."""
import time
import mmap
import struct
import tempfile

from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import sqlite3
from threading import Lock

from .chat_helpers import _load_contact_rows, _load_group_nickname_map_from_contact_db, _normalize_contact_text
from .chat_search_index import (get_chat_search_index_status, get_chat_search_index_db_path,
                                start_chat_search_index_build, _iter_message_db_paths)

_pool = ThreadPoolExecutor(1, thread_name_prefix="global-search")
_lock = Lock()
_current = None
_future = None


def connect(path):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def normalize(value):
    return ''.join(value.lower().split()).replace('\0', '').encode()


def moments(path, parse):
    if not path.exists():
        return
    with closing(connect(path)) as db:
        for tid, author, xml in db.execute("SELECT tid,user_name,content FROM SnsTimeLine"):
            item = parse(xml.decode(errors="replace") if isinstance(xml, bytes) else xml or "", author)
            parts = [author, item.get('contentDesc'), item.get('title'), item.get('contentUrl')]
            parts.extend(item.get('likeNicknames') or [])
            for c in item.get('comments') or []:
                parts.append(f"{c.get('nickname') or c.get('username')} {c.get('refNickname') or ''}：{c.get('content') or ''}")
            yield dict(time=int(item.get('createTime') or 0), name=author, id=str(tid),
                       text='\n'.join(str(x) for x in parts if x), kind='sns')


class _MappedFile:
    """Read-only search bytes or packed 64-bit offsets shared by request threads."""

    def __init__(self, file, fmt=None):
        self.file = file
        self.fmt = fmt
        file.flush()
        self.size = file.tell()
        self.map = mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) if self.size else None

    def __len__(self):
        return self.size // 8 if self.fmt else self.size

    def __getitem__(self, i):
        return struct.unpack_from(self.fmt, self.map, i * 8)[0]

    def find(self, needle, pos):
        return self.map.find(needle, pos) if self.map else -1

    def __del__(self):
        if getattr(self, 'map', None):
            self.map.close()
        self.file.close()


class _DiskPosts:
    def __init__(self, posts):
        self.db = sqlite3.connect('', check_same_thread=False)
        self.lock = Lock()
        self.db.execute('PRAGMA cache_size=-2048')
        self.db.execute('PRAGMA temp_store=FILE')
        self.db.execute('CREATE TABLE raw (stamp INTEGER, payload TEXT)')
        self.db.executemany('INSERT INTO raw VALUES (?, ?)', ((p['time'], json.dumps(p, ensure_ascii=False)) for p in posts))
        self.db.execute('CREATE TABLE posts (payload TEXT)')
        self.db.execute('INSERT INTO posts SELECT payload FROM raw ORDER BY stamp DESC, rowid ASC')
        self.db.execute('DROP TABLE raw')
        self.db.commit()
        self.count = self.db.execute('SELECT count(*) FROM posts').fetchone()[0]

    def __len__(self):
        return self.count

    def __getitem__(self, i):
        with self.lock:
            row = self.db.execute('SELECT payload FROM posts WHERE rowid=?', (i + 1,)).fetchone()
        if row is None:
            raise IndexError(i)
        return json.loads(row[0])

    def __del__(self):
        db = getattr(self, 'db', None)
        if db is not None:
            db.close()


def prepare(index, sns, parse):
    posts = _DiskPosts(moments(sns, parse))
    data, starts, ids = (tempfile.TemporaryFile(buffering=1024 * 1024) for _ in range(3))

    def add(key, value):
        # Negative IDs refer to Moments. NUL stops matches spanning two records.
        starts.write(struct.pack('<Q', data.tell()))
        ids.write(struct.pack('<q', key))
        data.write(value + b'\0')

    i = 0
    post = posts[0] if len(posts) else None
    with closing(connect(index)) as db:
        for key, stamp, body in db.execute(
            "SELECT rowid,create_time,text FROM message_meta ORDER BY create_time DESC,rowid DESC"
        ):
            while post is not None and post['time'] >= stamp:
                add(-1-i, normalize(post['text']))
                i += 1
                post = posts[i] if i < len(posts) else None
            add(key, normalize(body))
    for j in range(i, len(posts)):
        add(-1-j, normalize(posts[j]['text']))
    return _MappedFile(data), _MappedFile(starts, '<Q'), _MappedFile(ids, '<q'), posts


def _resolve_group_senders(rows, contacts):
    """Resolve just this page, keeping member cards scoped to their room."""
    rooms = {}
    for row in rows:
        room = row.get('name') or ''
        if row['kind'] == 'chat' and room.endswith('@chatroom'):
            sender = row.pop('_sender_id', '')
            rooms.setdefault(room, {}).setdefault(sender, []).append(row)
    if not rooms:
        return
    try:
        people = _load_contact_rows(contacts, list({u for members in rooms.values() for u in members if u}))
    except sqlite3.Error:
        people = {}

    for room, members in rooms.items():
        cards = _load_group_nickname_map_from_contact_db(contacts, room, list(members))
        for uid, messages in members.items():
            person = people.get(uid, {})
            for row in messages:
                candidates = (person.get('remark'), cards.get(uid), person.get('nick_name'), row['sender'])
                names = (_normalize_contact_text(value) for value in candidates)
                name = next((s for s in names if s and s not in (uid, room)
                             and not s.lower().startswith('wxid_')), '')
                fallback = '我' if row.pop('_self', False) else '群成员'
                row['sender'] = name or fallback


def lookup(snapshot, index, query, cursor, scope):
    data, starts, ids, posts = snapshot
    needle = normalize(query)
    rows = []
    if scope == 'sns':
        for j in range(cursor, len(posts) if needle else 0):
            post = posts[j]
            if needle in normalize(post['text']):
                if len(rows) == 40:
                    return dict(rows=rows, next=j)
                rows.append(post)
        return dict(rows=rows, next=None)
    next_cursor = None
    pos = starts[cursor] if cursor < len(ids) else len(data)
    with closing(connect(index)) as db:
        while needle:
            found = data.find(needle, pos)
            if found < 0:
                break
            i = bisect_right(starts, found) - 1
            pos = starts[i+1] if i+1 < len(ids) else len(data)
            key = ids[i]
            if scope == 'chat' and key < 0:
                continue
            if len(rows) == 40:
                next_cursor = i
                break
            if key < 0:
                rows.append(posts[-key-1])
            else:
                hit = json.loads(db.execute("SELECT payload_json FROM message_fts WHERE rowid=?", (key,)).fetchone()[0])
                body = '\n'.join(str(hit[k]) for k in ('content','title','url','quoteTitle','quoteContent','amount') if hit.get(k))
                rows.append(dict(kind='chat', id=hit['id'], time=hit.get('createTime'), name=hit.get('username'),
                                 sender=hit.get('senderDisplayName') or hit.get('senderUsername'), text=body))
                if (hit.get('username') or '').endswith('@chatroom'):
                    rows[-1].update(_sender_id=hit.get('senderUsername') or '', _self=hit.get('isSent'))
    _resolve_group_senders(rows, index.parent / 'contact.db')
    return dict(rows=rows, next=next_cursor)


def search(account, parse, version, q, cursor, scope):
    global _current, _future
    status = get_chat_search_index_status(account)['index']
    if not status["ready"]:
        return dict(state='building' if status['build'].get('status') == 'building' else 'missing',
                    error=status['build'].get('error'))
    index = get_chat_search_index_db_path(account)
    sns = account / 'sns.db'
    # Session and contact changes alone do not change searchable message text.
    modified = max((path.stat().st_mtime_ns for path in _iter_message_db_paths(account)
                    if path.is_file()), default=0)
    changed = modified > status['indexMtimeNs']
    build = status['build']
    refreshing = build.get('status') == 'building'
    # Keep serving the published snapshot during sync. Limit repeat rebuilds
    # while the desktop client is continuously appending messages.
    if changed and not refreshing and time.time() - (build.get('finishedAt') or 0) > 900:
        start_chat_search_index_build(account, rebuild=True, source='decrypted')
        refreshing = True
    key = (index, version(index), version(sns))
    with _lock:
        if key != _current or (_future and _future.done() and _future.exception()):
            if _future and not _future.done():
                return dict(state='warming')
            _future = _pool.submit(prepare, index, sns, parse)
            _current = key
        future = _future
    if not future.done():
        return dict(state='warming')
    snapshot = future.result()
    result = lookup(snapshot, index, q, cursor, scope)
    if version(index) != key[1]:
        return dict(state='warming')
    return dict(state='ready', stale=changed and not refreshing, refreshing=refreshing,
                builtAt=status['meta'].get('built_at'), chats=len(snapshot[2])-len(snapshot[3]),
                posts=len(snapshot[3]), **result)
