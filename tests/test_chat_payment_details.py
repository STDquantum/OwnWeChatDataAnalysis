import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from wechat_decrypt_tool.chat_helpers import _parse_app_message


def parse(info):
    return _parse_app_message(f"<appmsg><type>2001</type><wcpayinfo>{info}</wcpayinfo></appmsg>")


def test_different_shares():
    card = parse("<newaa><newaatype>3</newaatype><payerlist>a,350,1|b,4217,1</payerlist></newaa>")
    assert card["collectionDetail"] == "2人 · 合计 ¥45.67"
    assert card["paymentDetails"]["people"] == [
        {"username": "a", "cents": 350}, {"username": "b", "cents": 4217}
    ]


def test_incomplete_list_does_not_create_partial_total():
    card = parse("<newaa><newaatype>2</newaatype><payerlist>a,350,1|b,,1</payerlist></newaa>")
    assert not card["paymentDetails"]["people"]
    assert not card["collectionDetail"]


def test_packet_public_details_only():
    card = parse(
        "<sendertitle>群收款</sendertitle><nativeurl><![CDATA[wxpay://open?sign=private&total_num=1]]></nativeurl>"
        "<exclusive_recv_username>member</exclusive_recv_username><corpname>封面</corpname>"
    )
    assert card["renderType"] == "redPacket"
    assert card["paymentDetails"] == {"people": [{"username": "member"}], "coverName": "封面", "count": 1}
    assert not parse("<sendertitle>新年快乐</sendertitle>")["paymentDetails"]

def test_transfer_roles_survive_receipt_and_missing_payer():
    from wechat_decrypt_tool.chat_helpers import _payment_chat_fields

    def fields(subtype, payer, conversation):
        parsed = _parse_app_message(
            f"<appmsg><type>2000</type><wcpayinfo><paysubtype>{subtype}</paysubtype>"
            f"<payer_username>{payer}</payer_username><receiver_username><![CDATA[b]]></receiver_username>"
            "</wcpayinfo></appmsg>"
        )
        return _payment_chat_fields(parsed, conversation, "a")["paymentDetails"]["people"]

    expected = [
        {"role": "payer", "username": "a", "isSelf": True},
        {"role": "receiver", "username": "b", "isSelf": False},
    ]
    assert fields(1, "a", "room@chatroom") == fields(3, "a", "room@chatroom") == expected
    assert fields(3, "", "b") == expected
    assert fields(3, "", "room@chatroom") == expected[1:]


def test_another_transfer_with_same_amount_cannot_confirm_a_known_id():
    from wechat_decrypt_tool.routers.chat import _postprocess_transfer_messages

    messages = [
        dict(renderType="transfer", transferId="first", paySubType="1", amount="￥9.00", createTime=100),
        dict(renderType="transfer", transferId="second", paySubType="3", amount="￥9.00", createTime=120),
    ]
    _postprocess_transfer_messages(messages)
    assert messages[0]["paySubType"] == "1"


def test_packet_covers_only_include_supported_image_links():
    base = "https://snssvppich.video.qq.com/svid/"
    parsed = parse(
        f"<senderc2cshowsourceurl><![CDATA[{base}sent.png?x=1]]></senderc2cshowsourceurl>"
        f"<receiverc2cshowsourceurl>{base}received.png</receiverc2cshowsourceurl>"
        f"<recshowsourceurl>{base}portrait.jpg</recshowsourceurl>"
        "<detailshowsourceurl>https://snssvp.video.qq.com.other.example/svid/1</detailshowsourceurl>"
    )
    assert parsed["paymentDetails"]["covers"] == {
        "sent": base + "sent.png?x=1", "received": base + "received.png", "portrait": base + "portrait.jpg",
    }


def test_receipt_finds_original_by_exact_id_across_shards(tmp_path):
    import hashlib
    import sqlite3
    from contextlib import closing
    from wechat_decrypt_tool.routers.chat import _postprocess_special_message_content, _resolve_packet_anchor

    table = "Msg_" + hashlib.md5(b"room").hexdigest()
    raw = '你领取了小林的<_wc_custom_link_ href="weixin://weixinhongbao/opendetail?sendid=123&amp;sign=private">红包</_wc_custom_link_>'
    for shard, send_id in [(0, "123"), (1, "1234")]:
        with closing(sqlite3.connect(tmp_path / f"message_{shard}.db")) as db:
            db.execute(f"CREATE TABLE {table}(local_id,local_type,compress_content,message_content)")
            packet = f"<appmsg><type>2001</type><wcpayinfo><nativeurl>wxpay://open?sendid={send_id}&amp;ver=1</nativeurl></wcpayinfo></appmsg>"
            db.execute(f"INSERT INTO {table} VALUES(1,?,NULL,?)", (49 | (2001 << 32), packet))
            db.execute(f"INSERT INTO {table} VALUES(2,10000,NULL,?)", (raw,))
            db.commit()
    receipt = {"type": 10000, "id": f"message_1:{table}:2", "_rawText": raw}
    _postprocess_special_message_content(message=receipt, sender_contact_rows={}, fallback_display_names={})
    assert "private" not in str(receipt)
    assert receipt["packetAnchor"] == "packet:" + receipt["id"]
    assert _resolve_packet_anchor(tmp_path, "room", receipt["id"]) == f"message_0:{table}:1"
