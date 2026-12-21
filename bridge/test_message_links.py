"""Synthetic shared-card parsing and source projection; no WeChat data or network.

Copyright 2026 Know Your Friends contributors. SPDX-License-Identifier: Apache-2.0
"""
import hashlib
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from xml.sax.saxutils import escape

from backend_contracts import QUOTED_REPLY_TYPE
from chat_server import classify
from message_links import (MAX_URL_LENGTH, MAX_XML_LENGTH, appmsg_notice, link_metadata, pat_line, record_metadata,
                           red_packet_metadata, transfer_metadata)
from wechat_source import WeChatSource


def card(subtype=5, title="🌿 合成分享：周末散步", description="合成分享说明", url="https://example.invalid/note?a=1&b=2", extra=""):
    target = "<url>" + escape(url) + "</url>" if url is not None else ""
    return (f"<msg><appmsg><type>{subtype}</type><title>{escape(title)}</title>"
            f"<des>{escape(description)}</des>{target}{extra}</appmsg>"
            "<appinfo><appname>小红书</appname></appinfo></msg>")


class SharedLinkMetadataTests(unittest.TestCase):
    def test_link_fields_preserve_emoji_cdata_and_xml_entities(self):
        xml = card().replace("<des>合成分享说明</des>", "<des><![CDATA[<b>合成</b> & 说明]]></des>")
        self.assertEqual(link_metadata(49, xml), {
            "title": "🌿 合成分享：周末散步", "description": "<b>合成</b> & 说明",
            "url": "https://example.invalid/note?a=1&b=2", "source": "小红书"})

    def test_sender_prefix_declaration_and_bare_appmsg_are_supported(self):
        for xml in ("synthetic-user:\n" + card(), '<?xml version="1.0"?>' + card(),
                    '<appmsg><type>5</type><title>分享</title><url>https://example.invalid</url></appmsg>'):
            with self.subTest(xml=xml):
                self.assertIsNotNone(link_metadata(49, xml))

    def test_both_packed_and_xml_subtypes_are_supported(self):
        for subtype in (5, 33, 36):
            for kind, xml in ((49, card(subtype)), ((subtype << 32) | 49, card(subtype)),
                              ((subtype << 32) | 49, card(subtype).replace(f"<type>{subtype}</type>", ""))):
                with self.subTest(kind=kind):
                    self.assertEqual(link_metadata(kind, xml)["url"], "https://example.invalid/note?a=1&b=2")

    def test_miniprogram_without_url_keeps_card_without_guessing_target(self):
        xml = card(33, url=None, extra='<weappinfo><appid>synthetic-app</appid><pagepath>pages/note</pagepath></weappinfo>')
        self.assertEqual(link_metadata((33 << 32) | 49, xml)["url"], None)

    def test_source_display_name_and_embedded_appname(self):
        xml = card(extra="<sourcedisplayname>合成应用</sourcedisplayname>")
        self.assertEqual(link_metadata(49, xml)["source"], "合成应用")
        xml = card(extra="<appinfo><appname>内嵌应用</appname></appinfo>")
        self.assertEqual(link_metadata(49, xml)["source"], "内嵌应用")

    def test_only_explicit_safe_web_targets_are_clickable(self):
        for url in ("javascript:alert(1)", "data:text/html,x", "file:///C:/synthetic.txt", "wx://note",
                    "//example.invalid/path", "https://", "https://user:pass@example.invalid",
                    "https://@example.invalid", "https://example.invalid:bad/", "https://example.invalid:99999/", "https://[invalid]/",
                    "https://example.invalid/line\nfeed", "https://example.invalid/a b",
                    "https://example.invalid\\@other.invalid/", "https://example.invalid/" + "x" * MAX_URL_LENGTH):
            with self.subTest(url=url[:80]):
                metadata = link_metadata(49, card(url=url))
                self.assertIsNotNone(metadata)
                self.assertIsNone(metadata["url"])
        for url in ("https://example.invalid/path#note", "HTTP://example.invalid:8080/path"):
            with self.subTest(url=url):
                self.assertEqual(link_metadata(49, card(url=url))["url"], url)

    def test_quotes_files_music_and_nested_link_cards_stay_their_original_type(self):
        nested = "<refermsg>" + card() + "</refermsg>"
        for subtype in (3, 6, 51, 57, 76, 999):
            for kind in (49, (subtype << 32) | 49):
                with self.subTest(kind=kind):
                    self.assertIsNone(link_metadata(kind, card(subtype, extra=nested)))
        self.assertIsNone(link_metadata(QUOTED_REPLY_TYPE, card(5)))
        self.assertIsNone(link_metadata(1, card()))

    def test_malformed_entity_and_oversized_xml_are_rejected(self):
        for xml in ("plain title", "<msg><appmsg><type>5</type>",
                    '<!DOCTYPE msg [<!ENTITY title "synthetic">]>' + card(title="&title;"),
                    card(title="x" * MAX_XML_LENGTH), card().replace("<type>5</type>", "<type>５</type>"),
                    card().replace("<type>5</type>", "<type>0000000000000005untrusted</type>")):
            with self.subTest(xml=xml[:80]):
                self.assertIsNone(link_metadata(49, xml))

    def test_namespaced_and_invalid_unicode_xml_do_not_abort_message_windows(self):
        for xml in ('<msg xmlns="urn:synthetic"><appmsg><type>5</type></appmsg></msg>',
                    '<s:msg xmlns:s="urn:synthetic"><s:appmsg><s:type>5</s:type></s:appmsg></s:msg>',
                    '<msg><s:appmsg><type>5</type></s:appmsg></msg>',
                    '<msg xmlns:xml="urn:synthetic"><appmsg><type>5</type></appmsg></msg>',
                    card(title="synthetic\x00title"), card(title="synthetic\ud800title")):
            with self.subTest(xml=ascii(xml[:80])):
                self.assertIsNone(link_metadata(49, xml))

    def test_display_fields_are_bounded_without_truncating_url_into_another_target(self):
        metadata = link_metadata(49, card(title="a" * 900, description="b" * 3000,
                                         extra="<sourcedisplayname>" + "c" * 300 + "</sourcedisplayname>"))
        self.assertEqual(len(metadata["title"]), 512)
        self.assertEqual(len(metadata["description"]), 2000)
        self.assertEqual(len(metadata["source"]), 128)


class SourceSharedLinkProjectionTests(unittest.TestCase):
    def setUp(self):
        self.db = SimpleNamespace(account="synthetic-account",
                                  _msg_type_name=lambda kind: "文本" if kind == 1 else "应用消息",
                                  _friendly_content=lambda value, _kind: value.decode())
        self.source = WeChatSource(factory=lambda: self.db, classifier=classify)

    def render(self, content, kind=49, compressed=None, sender=2):
        record = (1, kind, sender, 1700000000, content, compressed, 100, 10)
        return self.source._render_row(self.db, "synthetic-friend",
                                       (record, "message__message_0.db", {1: "synthetic-self", 2: "synthetic-friend"}),
                                       {}, "synthetic-self")

    def test_shared_link_has_metadata_and_keeps_nontext_analysis_kind(self):
        for sender, side in ((1, "self"), (2, "other")):
            message = self.render(card(), sender=sender)
            self.assertEqual(message["kind"], "other")
            self.assertEqual(message["side"], side)
            self.assertEqual(message["text"], "🌿 合成分享：周末散步")
            self.assertEqual(message["link"], link_metadata(49, card()))
            self.assertNotIn("media", message)

    def test_compressed_and_bytes_share_payloads_keep_metadata(self):
        for content, compressed in ((card().encode(), None), ("[应用消息]", card().encode()), (None, card().encode())):
            with self.subTest(content=type(content).__name__):
                self.assertEqual(self.render(content, compressed=compressed)["link"], link_metadata(49, card()))

    def test_share_image_fields_do_not_turn_the_card_into_an_image_message(self):
        message = self.render(card(extra="<imgurl>https://example.invalid/cover.png</imgurl>"))
        self.assertEqual(message["kind"], "other")
        self.assertIsNotNone(message.get("link"))
        self.assertNotIn("media", message)

    def test_plain_messages_and_quoted_links_do_not_become_cards(self):
        message = self.render("看这里 https://example.invalid/note", kind=1)
        self.assertEqual(message["kind"], "text")
        self.assertNotIn("link", message)
        xml = card(57, title="收到", extra="<refermsg>" + card() + "</refermsg>")
        message = self.render(xml, kind=QUOTED_REPLY_TYPE)
        self.assertEqual((message["kind"], message["text"]), ("text", "收到"))
        self.assertNotIn("link", message)


def pat(title='"合成好友" 拍了拍我;return [Fireworks];'):
    return (f"<msg><appmsg><title>{escape(title)}</title><type>62</type>"
            "<patinfo><fromusername>synthetic-friend</fromusername></patinfo></appmsg></msg>")


class PatNoticeTests(unittest.TestCase):
    def test_pat_is_named_from_packed_or_xml_subtype(self):
        self.assertEqual(appmsg_notice((62 << 32) | 49, ""), "pat")
        self.assertEqual(appmsg_notice(49, pat()), "pat")
        for kind, xml in ((49, card()), ((5 << 32) | 49, pat()), (1, pat()), (49, "<msg><appmsg>"),
                          (49, '<!DOCTYPE msg [<!ENTITY t "x">]>' + pat()), ("49", pat())):
            with self.subTest(kind=kind, xml=str(xml)[:40]):
                self.assertIsNone(appmsg_notice(kind, xml))

    def test_source_marks_pat_rows_and_keeps_their_text_and_kind(self):
        source = SourceSharedLinkProjectionTests()
        source.setUp()
        message = source.render(pat(), kind=(62 << 32) | 49)
        self.assertEqual(message["notice"], "pat")
        self.assertEqual((message["kind"], message["text"]), ("other", '"合成好友" 拍了拍我;return [Fireworks];'))
        self.assertNotIn("link", message)
        self.assertNotIn("notice", source.render(card()))


def record_item(datatype, sender, desc="", title="", created=1796180000, extra=""):
    parts = [f'<dataitem datatype="{datatype}" dataid="synthetic">', f"<sourcename>{escape(sender)}</sourcename>",
             "<sourceheadurl>https://example.invalid/head.png</sourceheadurl>",
             "<sourcetime>2026-12-02 11:59</sourcetime>"]
    if desc:
        parts.append(f"<datadesc>{escape(desc)}</datadesc>")
    if title:
        parts.append(f"<datatitle>{escape(title)}</datatitle>")
    if created is not None:
        parts.append(f"<srcMsgCreateTime>{created}</srcMsgCreateTime>")
    return "".join(parts) + extra + "</dataitem>"


def record_info(title, items):
    return (f"<recordinfo><title>{escape(title)}</title><desc>synthetic</desc>"
            f'<datalist count="{len(items)}">{"".join(items)}</datalist></recordinfo>')


def forwarded(title="合成群 甲和乙的聊天记录", items=None, cdata=True):
    info = record_info(title, items if items is not None else [
        record_item(1, "甲", "第一句\n换行"), record_item(1, "乙", '[语音] 3"')])
    inner = f"<![CDATA[{info}]]>" if cdata else escape(info)
    return (f'<?xml version="1.0"?>\n<msg><appmsg appid="" sdkver="0"><title>{escape(title)}</title>'
            f"<des>甲: 第一句</des><type>19</type><url /><appattach><totallen>0</totallen></appattach>"
            f"<recorditem>{inner}</recorditem></appmsg></msg>")


class ForwardedRecordTests(unittest.TestCase):
    """Added 2026-12-02: forwarded chat records (合并转发), shaped like WeChat 4.1's own XML."""

    def test_record_entries_keep_sender_time_and_text_without_avatars(self):
        for cdata in (True, False):
            with self.subTest(cdata=cdata):
                record = record_metadata((19 << 32) | 49, forwarded(cdata=cdata))
                self.assertEqual(record, {"title": "合成群 甲和乙的聊天记录", "items": [
                    {"kind": "text", "sender": "甲", "text": "第一句\n换行", "time": 1796180000000, "timeText": "2026-12-02 11:59"},
                    {"kind": "text", "sender": "乙", "text": '[语音] 3"', "time": 1796180000000, "timeText": "2026-12-02 11:59"}]})
                self.assertNotIn("example.invalid", repr(record))
        self.assertIsNotNone(record_metadata(49, forwarded()), "the XML subtype alone is enough")

    def test_non_text_entries_use_wechat_labels_and_nested_records_open(self):
        inner = record_info("内层记录", [record_item(1, "丙", "内层内容")])
        record = record_metadata((19 << 32) | 49, forwarded(items=[
            record_item(2, "甲"), record_item(8, "乙", title="方案.pdf"), record_item(5, "甲", "说明", "合成文章"),
            record_item(17, "乙", "内层", extra=f"<recordxml>{inner}</recordxml>"),
            record_item(99, "甲", "未知类型的说明", created=None)]))
        texts = [item["text"] for item in record["items"]]
        self.assertEqual(texts, ["[图片]", "[文件] 方案.pdf", "[链接] 合成文章", "[聊天记录] 内层记录", "未知类型的说明"])
        self.assertEqual(record["items"][3]["record"], {"title": "内层记录", "items": [
            {"kind": "text", "sender": "丙", "text": "内层内容", "time": 1796180000000, "timeText": "2026-12-02 11:59"}]})
        self.assertNotIn("time", record["items"][4])

    def test_other_cards_malformed_and_entity_xml_are_not_records(self):
        for kind, xml in ((49, card()), ((5 << 32) | 49, forwarded()), (1, forwarded()), ("49", forwarded()),
                          (49, "<msg><appmsg>"), (49, '<!DOCTYPE msg [<!ENTITY t "x">]>' + forwarded())):
            with self.subTest(kind=kind, xml=str(xml)[:40]):
                self.assertIsNone(record_metadata(kind, xml))
        broken = forwarded().replace("<datalist", "<datalist><broken")
        self.assertEqual(record_metadata((19 << 32) | 49, broken), {"title": "合成群 甲和乙的聊天记录", "items": []})

    def test_entries_are_bounded(self):
        many = [record_item(1, "甲", "x" * 9000)] + [record_item(1, "乙", "短句")] * 700
        record = record_metadata((19 << 32) | 49, forwarded(items=many))
        self.assertEqual(len(record["items"]), 500)
        self.assertEqual(len(record["items"][0]["text"]), 4000)
        self.assertIsNone(record_metadata((19 << 32) | 49, forwarded(items=[record_item(1, "甲", "x" * 9000)] * 300)),
                          "an oversized row is left as a plain title")

    def test_source_keeps_the_record_and_its_title_as_text(self):
        source = SourceSharedLinkProjectionTests()
        source.setUp()
        message = source.render(forwarded(), kind=(19 << 32) | 49)
        self.assertEqual((message["kind"], message["text"]), ("other", "合成群 甲和乙的聊天记录"))
        self.assertEqual(len(message["record"]["items"]), 2)
        self.assertNotIn("link", message)
        self.assertNotIn("media", message)
        self.assertNotIn("record", source.render(card()))


def red_packet(title="恭喜发财，大吉大利", greeting="合成祝福", subtype=2001):
    return (f"<msg><appmsg><title><![CDATA[{title}]]></title><type>{subtype}</type><wcpayinfo>"
            f"<sendertitle><![CDATA[{greeting}]]></sendertitle><receivertitle>已领取</receivertitle>"
            "<feedesc>88.00</feedesc></wcpayinfo></appmsg></msg>")


class RedPacketMetadataTests(unittest.TestCase):
    def test_packed_and_xml_subtypes_keep_only_title_and_sender_greeting(self):
        expected = {"title": "恭喜发财，大吉大利", "greeting": "合成祝福"}
        for local_type in (49, 8594229559345):
            with self.subTest(local_type=local_type):
                value = red_packet_metadata(local_type, red_packet())
                self.assertEqual(value, expected)
                self.assertNotIn("88.00", repr(value))
                self.assertNotIn("已领取", repr(value))

    def test_fields_are_bounded_and_other_or_unsafe_cards_are_rejected(self):
        value = red_packet_metadata(49, red_packet(title="题" * 900, greeting="祝" * 600))
        self.assertEqual((len(value["title"]), len(value["greeting"])), (512, 256))
        for local_type, xml in ((49, card()), (8594229559345, card(2000)), (1, red_packet()),
                                (49, red_packet(subtype=2003)), (49, "<msg><appmsg>"),
                                (49, '<!DOCTYPE msg [<!ENTITY t "x">]>' + red_packet())):
            with self.subTest(local_type=local_type, xml=xml[:50]):
                self.assertIsNone(red_packet_metadata(local_type, xml))

    def test_source_projects_a_red_packet_without_turning_it_into_a_link_or_media(self):
        source = SourceSharedLinkProjectionTests()
        source.setUp()
        message = source.render(red_packet(), kind=8594229559345)
        self.assertEqual(message["redPacket"], {"title": "恭喜发财，大吉大利", "greeting": "合成祝福"})
        self.assertEqual((message["kind"], message["text"]), ("other", "合成祝福"))
        self.assertNotIn("link", message)
        self.assertNotIn("media", message)


class TransferAndPatLineTests(unittest.TestCase):
    """Added 2026-12-12: who paid whom, how much and in what state, written from the owner's side."""

    @staticmethod
    def transfer(code, fee="￥588.00", memo=""):
        return (49 | 2000 << 32, f"<msg><appmsg><title>微信转账</title><type>2000</type><wcpayinfo>"
                f"<paysubtype>{code}</paysubtype><feedesc><![CDATA[{fee}]]></feedesc>"
                f"<pay_memo><![CDATA[{memo}]]></pay_memo></wcpayinfo></appmsg></msg>")

    def test_started_accepted_and_returned_transfers_name_the_payer(self):
        cases = (("1", False, "pending", "对方向我转账 ¥588.00，等待我收款"),
                 ("8", True, "pending", "我向对方转账 ¥588.00，等待对方收款"),
                 ("3", True, "accepted", "我收下了对方转来的 ¥588.00"),
                 ("3", False, "accepted", "对方收下了我转的 ¥588.00"),
                 ("4", False, "returned", "对方退还了我转的 ¥588.00"))
        for code, from_self, state, text in cases:
            with self.subTest(code=code, from_self=from_self):
                local_type, content = self.transfer(code)
                value = transfer_metadata(local_type, content, from_self)
                self.assertEqual((value["state"], value["text"]), (state, "[转账] " + text))

    def test_memo_and_non_transfers(self):
        local_type, content = self.transfer("1", memo="饭钱")
        self.assertTrue(transfer_metadata(local_type, content, False)["text"].endswith("，附言：饭钱"))
        self.assertIsNone(transfer_metadata(49 | 5 << 32, content, False))
        self.assertIsNone(transfer_metadata(1, content, False))
        self.assertIsNone(transfer_metadata(local_type, "<msg><appmsg><type>2000</type></appmsg></msg>", False))

    def test_pat_line_keeps_wechat_sentence(self):
        self.assertEqual(pat_line('"小周" 拍了拍我'), "[拍一拍] 小周 拍了拍我")
        self.assertEqual(pat_line(""), "[拍一拍] 对方拍了拍我")


if __name__ == "__main__":
    unittest.main()
