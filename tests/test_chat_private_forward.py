from wechat_decrypt_tool.routers.chat import _append_full_messages_from_rows


def render_forward(account_dir, body):
    messages = []
    row = dict(local_id=1, server_id=2, sort_seq=3, create_time=4,
               local_type=49 | (19 << 32), sender_username="wxid_self",
               real_sender_id=1, compress_content=None, message_content=body)
    _append_full_messages_from_rows(
        merged=messages, sender_usernames=[], quote_usernames=[], pat_usernames=set(),
        rows=[row], db_path=account_dir / "message.db", table_name="Msg_test",
        username="peer", account_dir=account_dir, is_group=False, my_rowid=1,
        self_username="wxid_self", resource_conn=None, resource_chat_id=None,
    )
    return messages[0]


def test_private_forward_with_sender_prefix(tmp_path):
    record = '<recordinfo><datalist count="1"><dataitem datatype="1"/></datalist></recordinfo>'
    message = render_forward(tmp_path, (
        'wxid_self:\n<msg><?xml version="1.0"?><appmsg><title>History</title>'
        f'<des>Preview</des><type>19</type><recorditem><![CDATA[{record}]]></recorditem>'
        '</appmsg></msg>'
    ))
    assert message["renderType"] == "chatHistory"
    assert message["content"] == "Preview"
    assert message["recordItem"] == record

