import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest
from wechat_decrypt_tool import global_search as gs


def test_disk_posts_order_and_threads():
    posts = [dict(time=t, name=str(i), text='hello', kind='sns', id=str(i)) for i, t in enumerate([2, 5, 5, 1])]
    disk = gs._DiskPosts(iter(posts))
    expected = sorted(posts, key=lambda p: p['time'], reverse=True)
    assert len(disk) == len(expected)
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert list(pool.map(disk.__getitem__, [0, 1, 2, 3] * 10)) == expected * 10
    with pytest.raises(IndexError):
        disk[4]
    assert len(gs._DiskPosts(iter(()))) == 0


def test_merged_pagination_and_scope(tmp_path, monkeypatch):
    index = tmp_path / 'index.db'
    with sqlite3.connect(index) as db:
        db.execute('CREATE TABLE message_meta (create_time INTEGER, text TEXT)')
        db.execute('CREATE TABLE message_fts (payload_json TEXT)')
        for i in range(53):
            db.execute('INSERT INTO message_meta VALUES (?, ?)', (i * 2, 'Needle chat'))
            payload = dict(id=f'message_0:Msg_test:{i}', createTime=i * 2, username=f'chat{i}', content='Needle chat')
            db.execute('INSERT INTO message_fts VALUES (?)', (json.dumps(payload),))
    posts = [dict(time=i * 2 + 1, name=f'sns{i}', text='Needle post', kind='sns', id=str(i)) for i in range(53)]
    monkeypatch.setattr(gs, 'moments', lambda *args: iter(posts))
    snap = gs.prepare(index, tmp_path / 'sns.db', None)
    def collect(scope):
        rows, cursor = [], 0
        while True:
            page = gs.lookup(snap, index, ' NEEDLE ', cursor, scope)
            rows.extend(page['rows'])
            if page['next'] is None:
                return rows
            assert page['next'] > cursor
            cursor = page['next']
    rows = collect('all')
    assert len(rows) == 106
    assert len({r['name'] for r in rows}) == 106
    assert [r['time'] for r in rows] == sorted((r['time'] for r in rows), reverse=True)
    assert len(collect('chat')) == 53
    assert collect('chat')[0]['id'] == 'message_0:Msg_test:52'
    assert len(collect('sns')) == 53
    assert gs.lookup(snap, index, 'missing', 0, 'all')['rows'] == []


def test_moments_comments_and_record_boundaries(tmp_path):
    sns = tmp_path / 'sns.db'
    index = tmp_path / 'index.db'
    with sqlite3.connect(index) as db:
        db.execute('CREATE TABLE message_meta (create_time INTEGER, text TEXT)')
    with sqlite3.connect(sns) as db:
        db.execute('CREATE TABLE SnsTimeLine (tid TEXT, user_name TEXT, content TEXT)')
        db.executemany('INSERT INTO SnsTimeLine VALUES (?, ?, ?)',
                       [('1', 'alpha', '1'), ('2', 'beta', '2')])

    def parse(xml, author):
        return dict(createTime=int(xml), contentDesc='正文',
                    comments=[dict(nickname='昵称', content='评论ABC')])

    snap = gs.prepare(index, sns, parse)
    for scope in ('all', 'sns'):
        for term in ('正文', '评论 abc', '昵称'):
            assert [r['id'] for r in gs.lookup(snap, index, term, 0, scope)['rows']] == ['2', '1']
        assert not gs.lookup(snap, index, 'ABCalpha', 0, scope)['rows']
    assert not gs.lookup(snap, index, '评论', 0, 'chat')['rows']


def test_group_sender_priority_and_room_isolation(monkeypatch):
    people = {'wxid_a': {'remark': '备注', 'nick_name': '昵称'},
              'wxid_b': {'nick_name': '昵称'}}
    monkeypatch.setattr(gs, '_load_contact_rows', lambda *_: people)
    monkeypatch.setattr(gs, '_load_group_nickname_map_from_contact_db',
                        lambda _, room, ids: {'wxid_a': '群名片', 'wxid_b': '群名片'}
                        if room == '1@chatroom' else {})
    rows = [dict(kind='chat', name=f'{room}@chatroom', sender=uid,
                 _sender_id=uid, _self=uid == 'wxid_self')
            for room, uid in [(1, 'wxid_a'), (1, 'wxid_b'), (2, 'wxid_b'),
                              (2, 'wxid_missing'), (2, 'wxid_self')]]
    gs._resolve_group_senders(rows, None)
    assert [r['sender'] for r in rows] == ['备注', '群名片', '昵称', '群成员', '我']
    assert all('_sender_id' not in r and '_self' not in r for r in rows)
