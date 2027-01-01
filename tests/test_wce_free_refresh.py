import hashlib
import importlib
import sqlite3
import struct
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
import wechat_decrypt_tool
rt = importlib.import_module('wechat_decrypt_tool.wce_free_realtime')
walmod = importlib.import_module('wechat_decrypt_tool.sqlite_wal')


def wal_bytes(frames):
    head = bytearray(32)
    struct.pack_into('>IIIIII', head, 0, 0x377f0682, 3007000, 4096, 1, 111, 222)
    state = walmod._checksum(bytes(head[:24]), '<')
    struct.pack_into('>II', head, 24, *state)
    out = bytearray(head)
    for pgno, dbsize, body in frames:
        header = bytearray(24)
        struct.pack_into('>IIII', header, 0, pgno, dbsize, 111, 222)
        state = walmod._checksum(body, '<', walmod._checksum(bytes(header[:8]), '<', state))
        struct.pack_into('>II', header, 16, *state)
        out += header + body
    return bytes(out)

@pytest.fixture
def mirror(tmp_path, monkeypatch):
    monkeypatch.setattr(rt.crypto, 'key_pair', lambda *a, **k: (b'k', b'm'))
    monkeypatch.setattr(rt.crypto, 'decrypt_page', lambda enc, mac, data, pgno: data)
    source = tmp_path / 'source.db'; plain = tmp_path / 'snapshot.db'
    source.write_bytes(b'A' * 4096 + b'B' * 4096)
    tailer = rt.WalTailer(source, plain, b'k' * 32)
    assert tailer.sync()
    return source, plain, tailer


def test_waits_for_commit_and_retries_partial_tail(mirror):
    source, plain, tailer = mirror
    wal = source.with_name(source.name + '-wal')
    pending = (2, 0, b'C' * 4096)
    committed = (2, 2, b'D' * 4096)
    wal.write_bytes(wal_bytes([pending]))
    tailer.sync()
    assert plain.read_bytes()[4096:] == b'B' * 4096
    wal.write_bytes(wal_bytes([pending, committed])[:-19])
    assert not tailer.sync()
    assert plain.read_bytes()[4096:] == b'B' * 4096
    wal.write_bytes(wal_bytes([pending, committed]))
    assert tailer.sync()
    assert plain.read_bytes()[4096:] == b'D' * 4096
    assert not tailer.sync()


def test_invalid_checksum_never_updates_snapshot_and_valid_retry_works(mirror):
    source, plain, tailer = mirror
    wal = source.with_name(source.name + '-wal')
    wal.write_bytes(wal_bytes([])); tailer.sync()
    valid = wal_bytes([(2, 2, b'C' * 4096)])
    broken = bytearray(valid); broken[-1] ^= 1; wal.write_bytes(broken)
    before = plain.read_bytes()
    with pytest.raises(ValueError, match='checksum'):
        tailer.sync()
    assert plain.read_bytes() == before
    wal.write_bytes(valid)
    assert tailer.sync()
    assert plain.read_bytes()[4096:] == b'C' * 4096


def test_changed_main_database_rebuilds_snapshot(mirror):
    source, plain, tailer = mirror
    source.write_bytes(b'A' * 4096 + b'Q' * 4096)
    assert tailer.sync()
    assert plain.read_bytes()[4096:] == b'Q' * 4096


def test_event_contains_identity_and_scan_failure_is_retried(tmp_path, monkeypatch):
    account = tmp_path / 'account'; output = tmp_path / 'decoded'; output.mkdir(); account.mkdir()
    username = 'friend'; table = 'Msg_' + hashlib.md5(username.encode()).hexdigest()
    with sqlite3.connect(output / 'session.db') as db:
        db.execute('create table SessionTable(username text)'); db.execute('insert into SessionTable values (?)',(username,))
    message = output / 'message_0.db'
    with sqlite3.connect(message) as db:
        db.execute(f'create table "{table}" (local_id integer, server_id integer, local_type integer, real_sender_id integer, create_time integer, origin_source integer, message_content blob, WCDB_CT_message_content integer)')
        db.execute(f'insert into "{table}" values (1, 10, 1, 2, 100, 0, ?, 0)', (b'old',))
    engine = rt.RealtimeEngine(account, output, b'k'*32)
    monkeypatch.setattr(engine, '_tailers_for_sources', lambda: [])
    assert engine.poll() == []
    with sqlite3.connect(message) as db:
        db.execute(f'insert into "{table}" values (2, 11, 1, 2, 101, 0, ?, 0)', (b'new message',))
    original = engine._collect_new
    monkeypatch.setattr(engine, '_collect_new', lambda *a: (_ for _ in ()).throw(sqlite3.OperationalError('busy')))
    assert engine.poll() == []
    assert 'busy' in engine.stats['last_error']
    monkeypatch.setattr(engine, '_collect_new', original)
    subscriber = engine.subscribe()
    events = engine.loop_once()
    assert len(events) == 1 and events[0]['username'] == username
    assert events[0]['message']['id'] == f'message_0:{table}:2'
    assert events[0]['message']['content'] == 'new message'
    assert subscriber.get_nowait() == events[0]

def test_real_encrypted_pages_wal_and_sqlite_message(tmp_path):
    import ctypes
    import os
    import shutil
    sql = ctypes.CDLL(str(Path(sys.base_prefix) / 'DLLs' / 'sqlite3.dll'))
    sql.sqlite3_open.argtypes = [ctypes.c_char_p, ctypes.POINTER(ctypes.c_void_p)]
    sql.sqlite3_file_control.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_void_p]
    sql.sqlite3_exec.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    sql.sqlite3_close.argtypes = [ctypes.c_void_p]
    original = tmp_path / 'original.db'; newer = tmp_path / 'newer.db'
    h = ctypes.c_void_p(); assert sql.sqlite3_open(str(original).encode(), ctypes.byref(h)) == 0
    reserve = ctypes.c_int(80); assert sql.sqlite3_file_control(h,b'main',38,ctypes.byref(reserve)) == 0
    assert sql.sqlite3_exec(h,b'PRAGMA page_size=4096; CREATE TABLE messages(id INTEGER PRIMARY KEY, text TEXT); INSERT INTO messages VALUES (1, "old");',None,None,None) == 0
    assert sql.sqlite3_close(h) == 0
    old = original.read_bytes(); assert old[20] == 80
    shutil.copyfile(original, newer)
    with sqlite3.connect(newer) as conn: conn.execute('INSERT INTO messages VALUES (2, ?)', ('new',))
    new = newer.read_bytes(); assert len(old) == len(new)
    secret = bytes(range(32)); salt = b'S' * 16; enc, mac = rt.crypto.key_pair(secret, salt)
    source = tmp_path / 'encrypted.db'; target = tmp_path / 'snapshot.db'
    source.write_bytes(b''.join(rt.crypto.encrypt_page(enc,mac,old[i:i+4096],i//4096+1,salt) for i in range(0,len(old),4096)))
    tailer = rt.WalTailer(source,target,secret); assert tailer.sync()
    conn=sqlite3.connect(f'file:{target}?mode=ro',uri=True)
    try: assert conn.execute('SELECT count(*) FROM messages').fetchone()[0] == 1
    finally: conn.close()
    changed = [i for i in range(0,len(old),4096) if old[i:i+4096] != new[i:i+4096]]
    assert changed
    frames = [(i//4096+1, len(new)//4096 if pos == len(changed)-1 else 0,
               rt.crypto.encrypt_page(enc,mac,new[i:i+4096],i//4096+1,salt)) for pos,i in enumerate(changed)]
    source.with_name(source.name+'-wal').write_bytes(wal_bytes(frames))
    assert tailer.sync()
    conn=sqlite3.connect(f'file:{target}?mode=ro',uri=True)
    try: assert conn.execute('SELECT text FROM messages ORDER BY id').fetchall() == [('old',),('new',)]
    finally: conn.close()

def test_manual_refresh_routes_use_free_backend_and_report_failures(tmp_path, monkeypatch):
    from starlette.requests import Request
    import wechat_decrypt_tool.routers
    chat = importlib.import_module('wechat_decrypt_tool.routers.chat')
    service = importlib.import_module('wechat_decrypt_tool.wce_free_realtime_service')
    monkeypatch.setenv('WCE_FREE_BACKEND','1')
    monkeypatch.setattr(chat, '_resolve_account_dir', lambda account: tmp_path)
    monkeypatch.setattr(service, 'sync_chat_snapshot', lambda account: {'status':'success','backend':'wce_free','updated':1})
    req = Request({'type':'http','method':'POST','path':'/','headers':[]})
    assert chat.sync_chat_realtime_messages(req, 'friend', 'account')['updated'] == 1
    assert chat.sync_chat_realtime_messages_all(req, 'account')['backend'] == 'wce_free'
    monkeypatch.setattr(service, 'sync_chat_snapshot', lambda account: (_ for _ in ()).throw(RuntimeError('invalid WAL')))
    with pytest.raises(chat.HTTPException) as err:
        chat.sync_chat_realtime_messages(req, 'friend', 'account')
    assert err.value.status_code == 503 and 'invalid WAL' in err.value.detail


def test_missing_source_does_not_claim_realtime_is_available(tmp_path, monkeypatch):
    service = importlib.import_module('wechat_decrypt_tool.wce_free_realtime_service')
    monkeypatch.setattr(service, 'get_account_keys_from_store', lambda name: {'db_key': 'a'*64})
    monkeypatch.setattr(service, 'resolve_source_account_dir', lambda path: None)
    with pytest.raises(RuntimeError, match='未找到微信源数据库目录'):
        service.ensure_engine(tmp_path)

def test_manual_refresh_http_returns_result_and_error(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    chat = importlib.import_module('wechat_decrypt_tool.routers.chat')
    service = importlib.import_module('wechat_decrypt_tool.wce_free_realtime_service')
    monkeypatch.setenv('WCE_FREE_BACKEND','1')
    monkeypatch.setattr(chat, '_resolve_account_dir', lambda account: tmp_path)
    monkeypatch.setattr(service, 'sync_chat_snapshot', lambda path: {'status':'success','backend':'wce_free','updated':1})
    app = FastAPI(); app.include_router(chat.router)
    with TestClient(app) as client:
        response=client.post('/api/chat/realtime/sync',params={'account':'account','username':'friend'})
        assert response.status_code==200 and response.json()['updated']==1
        monkeypatch.setattr(service, 'sync_chat_snapshot', lambda path: (_ for _ in ()).throw(RuntimeError('bad WAL')))
        response=client.post('/api/chat/realtime/sync',params={'account':'account','username':'friend'})
        assert response.status_code==503 and 'bad WAL' in response.json()['detail']

def test_restart_uses_last_committed_transaction_not_pending(mirror):
    source, plain, old_tailer = mirror
    wal = source.with_name(source.name + '-wal')
    wal.write_bytes(wal_bytes([(2,2,b'C'*4096), (2,0,b'D'*4096)]))
    restarted=rt.WalTailer(source,plain,b'k'*32)
    assert restarted.sync()
    assert plain.read_bytes()[4096:]==b'C'*4096
    assert not restarted.sync()


def test_decryption_failure_does_not_advance_cursor(mirror, monkeypatch):
    source, plain, tailer=mirror
    wal=source.with_name(source.name+'-wal'); wal.write_bytes(wal_bytes([])); tailer.sync()
    wal.write_bytes(wal_bytes([(2,2,b'D'*4096)]))
    before=plain.read_bytes(); offset=tailer.wal_offset
    monkeypatch.setattr(rt.crypto,'decrypt_page',lambda *args: (_ for _ in ()).throw(ValueError('bad hmac')))
    with pytest.raises(ValueError,match='hmac'): tailer.sync()
    assert plain.read_bytes()==before and tailer.wal_offset==offset
    monkeypatch.setattr(rt.crypto,'decrypt_page',lambda enc,mac,data,pgno:data)
    assert tailer.sync() and plain.read_bytes()[4096:]==b'D'*4096

def test_refuses_to_write_inside_source_db_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(rt.crypto,'key_pair',lambda *a,**kw:(b'k',b'm'))
    monkeypatch.setattr(rt.crypto,'decrypt_page',lambda enc,mac,data,pgno:data)
    storage=tmp_path/'db_storage'; storage.mkdir(); source=storage/'message.db'; source.write_bytes(b'A'*4096)
    target=storage/'new-subdir'/'copy.db'; before=source.read_bytes()
    with pytest.raises(ValueError,match='refusing to write'):
        rt.WalTailer(source,target,b'k'*32).sync()
    assert source.read_bytes()==before and not target.parent.exists()

def test_manual_refresh_does_not_start_background_polling(tmp_path, monkeypatch):
    import threading
    from types import SimpleNamespace
    service=importlib.import_module('wechat_decrypt_tool.wce_free_realtime_service')
    calls=[]
    engine=SimpleNamespace(_lock=threading.RLock(),stats={'last_error':'','pages_applied':1},loop_once=lambda **kwargs:[])
    monkeypatch.setattr(service,'ensure_engine',lambda account, **kw:(calls.append(kw) or engine))
    assert service.sync_chat_snapshot(tmp_path)['status']=='success'
    assert calls==[{'start':False}]

def test_encrypted_wal_to_real_message_event_end_to_end(tmp_path):
    import ctypes, shutil
    account=tmp_path/'source-account'; storage=account/'db_storage'/'message'; storage.mkdir(parents=True)
    output=tmp_path/'decoded'; output.mkdir(); username='friend'
    table='Msg_'+hashlib.md5(username.encode()).hexdigest()
    with sqlite3.connect(output/'session.db') as db:
        db.execute('CREATE TABLE SessionTable(username TEXT)'); db.execute('INSERT INTO SessionTable VALUES (?)',(username,))
    plain=tmp_path/'source-plain.db'; updated=tmp_path/'updated.db'
    sql=ctypes.CDLL(str(Path(sys.base_prefix)/'DLLs'/'sqlite3.dll'))
    sql.sqlite3_open.argtypes=[ctypes.c_char_p,ctypes.POINTER(ctypes.c_void_p)]
    sql.sqlite3_file_control.argtypes=[ctypes.c_void_p,ctypes.c_char_p,ctypes.c_int,ctypes.c_void_p]
    sql.sqlite3_exec.argtypes=[ctypes.c_void_p,ctypes.c_char_p,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p]
    sql.sqlite3_close.argtypes=[ctypes.c_void_p]
    h=ctypes.c_void_p(); assert sql.sqlite3_open(str(plain).encode(),ctypes.byref(h))==0
    reserve=ctypes.c_int(80); assert sql.sqlite3_file_control(h,b'main',38,ctypes.byref(reserve))==0
    ddl=(f'PRAGMA page_size=4096; CREATE TABLE "{table}"(local_id INTEGER,server_id INTEGER,local_type INTEGER,real_sender_id INTEGER,create_time INTEGER,origin_source INTEGER,message_content BLOB,WCDB_CT_message_content INTEGER); INSERT INTO "{table}" VALUES(1,10,1,2,100,0,\'old\',0);').encode()
    assert sql.sqlite3_exec(h,ddl,None,None,None)==0 and sql.sqlite3_close(h)==0
    before=plain.read_bytes(); shutil.copyfile(plain,updated)
    conn=sqlite3.connect(updated)
    try: conn.execute(f'INSERT INTO "{table}" VALUES(2,11,1,2,101,0,?,0)',(b'new',)); conn.commit()
    finally: conn.close()
    after=updated.read_bytes(); assert len(before)==len(after)
    secret=bytes(range(32)); salt=b'S'*16; enc,mac=rt.crypto.key_pair(secret,salt)
    source=storage/'message_0.db'
    source.write_bytes(b''.join(rt.crypto.encrypt_page(enc,mac,before[i:i+4096],i//4096+1,salt) for i in range(0,len(before),4096)))
    before_hash=hashlib.sha256(source.read_bytes()).hexdigest()
    engine=rt.RealtimeEngine(account,output,secret); subscriber=engine.subscribe()
    assert engine.loop_once()==[]
    # The initialization event, if present, does not represent a new message.
    while not subscriber.empty(): subscriber.get_nowait()
    changed=[i for i in range(0,len(before),4096) if before[i:i+4096]!=after[i:i+4096]]
    frames=[(i//4096+1,len(after)//4096 if j==len(changed)-1 else 0,
             rt.crypto.encrypt_page(enc,mac,after[i:i+4096],i//4096+1,salt)) for j,i in enumerate(changed)]
    (storage/'message_0.db-wal').write_bytes(wal_bytes(frames))
    events=engine.loop_once()
    assert len(events)==1 and events[0]['username']==username
    assert events[0]['message']['id']==f'message_0:{table}:2'
    assert events[0]['message']['content']=='new' and subscriber.get_nowait()==events[0]
    conn=sqlite3.connect(f'file:{output / "message_0.db"}?mode=ro',uri=True)
    try: assert conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]==2
    finally: conn.close()
    assert hashlib.sha256(source.read_bytes()).hexdigest()==before_hash

def test_sse_stream_delivers_a_message_to_subscriber(tmp_path):
    import json
    service=importlib.import_module('wechat_decrypt_tool.wce_free_realtime_service')
    engine=rt.RealtimeEngine(tmp_path,tmp_path,b'k'*32)
    stream=service.iter_events(engine,ready_payload={'type':'ready'},heartbeat_seconds=1)
    try:
        assert json.loads(next(stream).removeprefix('data:').strip())['type']=='ready'
        event={'type':'message','username':'friend','message':{'localId':2,'content':'new'}}
        engine._publish(event)
        lines=next(stream).strip().splitlines()
        assert lines[0]=='id: friend:2'
        assert json.loads(lines[1].removeprefix('data:').strip())==event
    finally: stream.close()

@pytest.mark.parametrize("chat_only", [True, False])
def test_voice_shards_sync_without_message_scan(tmp_path, monkeypatch, chat_only):
    output = tmp_path / 'decoded'
    output.mkdir()
    engine = rt.RealtimeEngine(tmp_path, output, b'k' * 32)
    source = engine.storage / 'message'
    source.mkdir(parents=True)
    expected = {'message_0.db', 'media_0.db', 'media_12.db'}
    for name in expected | {'media_path_index.db'}:
        (source / name).touch()
    synced, scanned = [], []

    def sync(tailer):
        synced.append(tailer.source.name)
        tailer.plain.touch()
        return True

    monkeypatch.setattr(rt.WalTailer, 'sync', sync)
    monkeypatch.setattr(engine, '_collect_new', lambda path, users: scanned.append(path.name) or [])
    engine.poll(chat_only=chat_only)
    assert set(synced) == expected
    assert scanned == ['message_0.db']


@pytest.mark.parametrize("mode", ["chat", "background", "sns"])
def test_refresh_scope_and_resource_only_change(tmp_path, monkeypatch, mode):
    output = tmp_path / "decoded"
    output.mkdir()
    engine = rt.RealtimeEngine(tmp_path, output, b"k" * 32)
    chat = {
        "message_0.db", "biz_message_2.db", "media_12.db", "contact.db", "session.db",
        "message_resource.db", "hardlink.db", "head_image.db", "emoticon.db", "message_revoke.db",
    }
    other = {"favorite.db", "general.db", "sns.db"}
    for name in chat | other | {"media_path_index.db", "message_fts.db", "chat_search_index.db"}:
        source = engine.storage / name.split(".")[0] / name
        source.parent.mkdir(parents=True, exist_ok=True)
        source.touch()

    synced, scanned = [], []
    def sync(tailer):
        synced.append(tailer.source.name)
        tailer.plain.touch()
        return tailer.source.name == "hardlink.db"

    monkeypatch.setattr(rt.WalTailer, "sync", sync)
    monkeypatch.setattr(engine, "_username_map", lambda: {})
    monkeypatch.setattr(engine, "_collect_new", lambda path, users: scanned.append(path.name) or [])
    if mode == "sns":
        engine.poll(only={"sns.db"})
        assert synced == ["sns.db"] and not scanned
        return
    subscriber = engine.subscribe()
    engine.loop_once(chat_only=mode == "chat")
    assert set(synced) == (chat if mode == "chat" else chat | other)
    assert scanned == ["biz_message_2.db", "message_0.db"]
    event = subscriber.get_nowait()
    assert event["type"] == "conversation_updated" and not event["contactsChanged"]
    assert subscriber.empty()


def test_contact_only_change_notifies_chat(tmp_path, monkeypatch):
    from types import SimpleNamespace
    engine = rt.RealtimeEngine(tmp_path, tmp_path, b'k' * 32)
    def source(name, changed):
        return SimpleNamespace(source=tmp_path / name, plain=tmp_path / name, sync=lambda: changed,
                               pages_applied=0, full_rebuilds=0)
    monkeypatch.setattr(engine, '_tailers_for_sources', lambda: [
        source('message_0.db', False), source('contact.db', True)
    ])
    events = engine.subscribe()
    engine.loop_once(chat_only=True)
    notice = events.get_nowait()
    assert notice['type'] == 'conversation_updated'
    assert notice['contactsChanged'] is True


def test_chat_refresh_excludes_sns_failure(tmp_path, monkeypatch):
    from types import SimpleNamespace
    engine=rt.RealtimeEngine(tmp_path,tmp_path,b'k'*32)
    good=SimpleNamespace(source=tmp_path/'message_0.db',plain=tmp_path/'message_0.db',sync=lambda:False,pages_applied=0,full_rebuilds=0)
    def fail(): raise ValueError('broken SNS')
    bad=SimpleNamespace(source=tmp_path/'sns.db',plain=tmp_path/'sns.db',sync=fail,pages_applied=0,full_rebuilds=0)
    monkeypatch.setattr(engine,'_tailers_for_sources',lambda:[good,bad])
    engine.loop_once(chat_only=True)
    assert engine.stats['last_error']==''
    engine.loop_once()
    assert 'broken SNS' in engine.stats['last_error']
