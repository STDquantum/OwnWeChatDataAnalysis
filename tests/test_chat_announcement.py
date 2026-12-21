import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from wechat_decrypt_tool.chat_helpers import _decode_message_content, _parse_app_message


class AnnouncementTest(unittest.TestCase):
    def parse(self, body):
        return _parse_app_message(f"<appmsg><type>87</type><announcement><![CDATA[{body}]]></announcement></appmsg>")

    def test_rich_notice(self):
        result = self.parse("""<group_notice_item><datalist>
            <dataitem datatype="8"><datafmt>.htm</datafmt><datadesc>485B</datadesc></dataitem>
            <dataitem datatype="1"><datadesc>A &amp; B</datadesc></dataitem>
            <dataitem datatype="2"><fullsize>123</fullsize><fullmd5>0123456789abcdef0123456789abcdef</fullmd5>
              <cdn_datakey>private</cdn_datakey></dataitem>
            <dataitem datatype="1"><datadesc>第二段</datadesc></dataitem>
            <dataitem datatype="2"/>
        </datalist></group_notice_item>""")
        self.assertEqual(result["renderType"], "announcement")
        self.assertEqual(result["content"], "A & B\n[图片]\n第二段\n[图片]")
        self.assertEqual(result["announcementItems"][1]["size"], 123)
        self.assertNotIn("private", str(result))

    def test_decoded_notice_with_query_params(self):
        raw = """<msg><appmsg><type>87</type><announcement><![CDATA[<group_notice_item><datalist>
            <dataitem datatype="8"><datafmt>.htm</datafmt><cdn_dataurl>file?a=1&amp;b=2</cdn_dataurl></dataitem>
            <dataitem datatype="1"><datadesc>问卷 https://example.org/?a=1&amp;b=2</datadesc></dataitem>
            <dataitem datatype="2"><fullsize>42</fullsize></dataitem>
        </datalist></group_notice_item>]]></announcement></appmsg></msg>"""
        decoded = _decode_message_content(None, raw.encode())
        result = _parse_app_message(decoded)
        self.assertEqual(result["content"], "问卷 https://example.org/?a=1&b=2\n[图片]")
        self.assertEqual(result["announcementItems"][1]["size"], 42)

    def test_textannouncement_fallback(self):
        raw = """<appmsg><type>87</type><announcement><![CDATA[<broken>]]></announcement>
            <textannouncement><![CDATA[请填写问卷]]></textannouncement></appmsg>"""
        self.assertEqual(_parse_app_message(raw)["announcementItems"], [{"content": "请填写问卷"}])

    def test_plain_and_malformed(self):
        self.assertEqual(self.parse("开会")["content"], "开会")
        self.assertEqual(self.parse("<group_notice_item>")["content"], "[群公告]")
