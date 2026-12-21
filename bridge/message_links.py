"""Display-only metadata for WeChat shared links; never fetch external resources.

Copyright 2026 Know Your Friends contributors. SPDX-License-Identifier: Apache-2.0
"""
from __future__ import annotations

from urllib.parse import urlsplit
from xml.etree import ElementTree


LINK_SUBTYPES = frozenset({5, 33, 36})
PAT_SUBTYPE = 62
MAX_XML_LENGTH = 128000
MAX_URL_LENGTH = 8192


def _text(parent, path, maximum):
    element = parent.find(path)
    return "".join(element.itertext()).strip()[:maximum] if element is not None else ""


def _web_url(value):
    """Only an explicit, bounded web address can become an external target."""
    if (not value or len(value) > MAX_URL_LENGTH or "\\" in value or
            any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in value)):
        return None
    try:
        parsed = urlsplit(value)
        # Accessing port also rejects malformed/out-of-range authorities.
        parsed.port
        if (parsed.scheme.lower() in ("http", "https") and parsed.hostname and
                parsed.username is None and parsed.password is None):
            return value
    except ValueError:
        pass
    return None


def link_metadata(local_type, content):
    """Read top-level shared-card fields without interpreting quoted/nested cards.

    The legacy message kind and analysis text stay unchanged. Mini-program cards
    may carry a usable web URL; their app IDs and page paths are never guessed
    into URLs. Missing or unsafe destinations still leave a recognizable card.
    """
    if (not isinstance(local_type, int) or local_type & 0xFFFFFFFF != 49 or
            local_type >> 32 not in ({0} | LINK_SUBTYPES) or
            not isinstance(content, str) or len(content) > MAX_XML_LENGTH or
            "<!DOCTYPE" in content.upper() or "<!ENTITY" in content.upper()):
        return None
    start = content.find("<")
    if start < 0:
        return None
    try:
        root = ElementTree.fromstring(content[start:].strip())
    except (ElementTree.ParseError, UnicodeError):
        return None
    app = root if root.tag == "appmsg" else root.find("./appmsg")
    if app is None:
        return None
    subtype = _text(app, "./type", 17)
    if subtype:
        if (len(subtype) > 10 or not subtype.isascii() or not subtype.isdecimal() or
                int(subtype) not in LINK_SUBTYPES):
            return None
    elif local_type >> 32 not in LINK_SUBTYPES:
        return None
    title = _text(app, "./title", 512)
    description = _text(app, "./des", 2000)
    source = (_text(app, "./sourcedisplayname", 128) or
              _text(app, "./appinfo/appname", 128) or _text(root, "./appinfo/appname", 128))
    url_element = app.find("./url")
    url = "".join(url_element.itertext()).strip() if url_element is not None else ""
    return {"title": title, "description": description, "url": _web_url(url), "source": source}


RECORD_SUBTYPE = 19
MAX_RECORD_XML_LENGTH = 2_000_000
MAX_RECORD_ITEMS = 500
MAX_RECORD_DEPTH = 3
MAX_RECORD_TEXT = 4000
# What WeChat shows for an entry of a forwarded chat record that is not plain text.
RECORD_ITEM_LABELS = {
    2: ("image", "[图片]"), 3: ("voice", "[语音]"), 4: ("video", "[视频]"), 5: ("link", "[链接]"),
    6: ("location", "[位置]"), 7: ("music", "[音乐]"), 8: ("file", "[文件]"), 15: ("video", "[视频]"),
    16: ("card", "[名片]"), 17: ("record", "[聊天记录]"), 19: ("miniprogram", "[小程序]"),
    22: ("channels", "[视频号]"), 23: ("channels", "[视频号直播]"), 29: ("music", "[音乐]"),
    37: ("sticker", "[表情]"),
}


def _record_items(info, depth, budget):
    items = []
    datalist = info.find("./datalist")
    for data in (datalist.findall("./dataitem") if datalist is not None else ()):
        if budget[0] <= 0:
            break
        budget[0] -= 1
        raw_type = (data.get("datatype") or "").strip()
        data_type = int(raw_type) if raw_type.isascii() and raw_type.isdecimal() and len(raw_type) <= 4 else 1
        kind, label = RECORD_ITEM_LABELS.get(data_type, ("text", ""))
        description = _text(data, "./datadesc", MAX_RECORD_TEXT)
        title = _text(data, "./datatitle", 512)
        if data_type == 1:
            text = description
        elif data_type in (5, 6, 8, 19, 22, 29, 33, 36):
            text = f"{label} {title or description}".strip()
        else:
            text = label or description or title or "[消息]"
        item = {"kind": kind, "sender": _text(data, "./sourcename", 128), "text": text}
        created = _text(data, "./srcMsgCreateTime", 12)
        if created.isascii() and created.isdecimal() and 0 < int(created) < 10_000_000_000:
            item["time"] = int(created) * 1000
        when = _text(data, "./sourcetime", 64)
        if when:
            item["timeText"] = when
        if data_type == 17:
            nested = data.find("./recordxml/recordinfo")
            if nested is not None and depth < MAX_RECORD_DEPTH:
                inner_title = _text(nested, "./title", 512) or title or description
                item["text"] = f"[聊天记录] {inner_title}".strip()
                item["record"] = {"title": inner_title, "items": _record_items(nested, depth + 1, budget)}
        items.append(item)
    return items


def record_metadata(local_type, content):
    """Read a forwarded chat record (合并转发): its title and each entry, nested records included.

    Added 2026-12-02. Entries keep only display text, sender name and time; their media and
    avatars stay unopened (a remote avatar URL is never kept).
    """
    if (not isinstance(local_type, int) or local_type & 0xFFFFFFFF != 49 or
            local_type >> 32 not in (0, RECORD_SUBTYPE) or not isinstance(content, str) or
            len(content) > MAX_RECORD_XML_LENGTH or "<!DOCTYPE" in content.upper() or "<!ENTITY" in content.upper()):
        return None
    start = content.find("<")
    if start < 0:
        return None
    try:
        root = ElementTree.fromstring(content[start:].strip())
    except (ElementTree.ParseError, UnicodeError):
        return None
    app = root if root.tag == "appmsg" else root.find("./appmsg")
    if app is None or _text(app, "./type", 17) != str(RECORD_SUBTYPE):
        return None
    title = _text(app, "./title", 512)
    record = {"title": title, "items": []}
    element = app.find("./recorditem")
    if element is None:
        return record
    # WeChat stores the record as escaped or CDATA text; an inline element is read as it is.
    nested = element.find("./recordinfo")
    if nested is not None:
        record["items"] = _record_items(nested, 1, [MAX_RECORD_ITEMS])
        return record
    inner = (element.text or "").strip()
    if not inner or "<!DOCTYPE" in inner.upper() or "<!ENTITY" in inner.upper():
        return record
    try:
        info = ElementTree.fromstring(inner[inner.find("<"):] if "<" in inner else inner)
    except (ElementTree.ParseError, UnicodeError):
        return record
    if info.tag != "recordinfo":
        info = info.find(".//recordinfo")
    if info is not None:
        record["items"] = _record_items(info, 1, [MAX_RECORD_ITEMS])
    return record


def appmsg_notice(local_type, content):
    """Name a type-49 row WeChat draws as a centred grey tip instead of a bubble.

    Added 2026-12-02: a "pat" (拍一拍) is app message subtype 62; its title is
    the finished sentence WeChat shows, such as '"A" 拍了拍我'.
    """
    if not isinstance(local_type, int) or local_type & 0xFFFFFFFF != 49:
        return None
    if local_type >> 32 == PAT_SUBTYPE:
        return "pat"
    if local_type >> 32 or not isinstance(content, str) or len(content) > MAX_XML_LENGTH:
        return None
    start = content.find("<")
    if start < 0 or "<!DOCTYPE" in content.upper() or "<!ENTITY" in content.upper():
        return None
    try:
        root = ElementTree.fromstring(content[start:].strip())
    except (ElementTree.ParseError, UnicodeError):
        return None
    app = root if root.tag == "appmsg" else root.find("./appmsg")
    return "pat" if app is not None and _text(app, "./type", 17) == str(PAT_SUBTYPE) else None


# Added 2026-12-12: transfers (app message subtype 2000) and pats reach the auto-reply conversation as one line
# each, so a reply knows who paid whom how much and in what state; neither starts nor cancels a round.
TRANSFER_SUBTYPE = 2000
TRANSFER_STARTED = frozenset({"1", "8", "9"})  # the sender pays; "3" accepts and "4" returns an earlier one
MAX_MEMO = 60


def _appmsg(content):
    if not isinstance(content, str) or len(content) > MAX_XML_LENGTH:
        return None
    start = content.find("<")
    if start < 0 or "<!DOCTYPE" in content.upper() or "<!ENTITY" in content.upper():
        return None
    try:
        root = ElementTree.fromstring(content[start:].strip())
    except (ElementTree.ParseError, UnicodeError):
        return None
    return root if root.tag == "appmsg" else root.find("./appmsg")


def transfer_metadata(local_type, content, from_self):
    """``{"state", "amount", "memo", "text"}`` of a WeChat transfer row, written from the owner's side ("我").

    ``from_self`` says whether the owner sent this row. A started transfer is paid by its sender; an accepted
    ("3") or returned ("4") one is answered by its sender, so the money came from the other side.
    """
    if not isinstance(local_type, int) or local_type & 0xFFFFFFFF != 49 or local_type >> 32 not in (0, TRANSFER_SUBTYPE):
        return None
    app = _appmsg(content)
    if app is None or (local_type >> 32 == 0 and _text(app, "./type", 17) != str(TRANSFER_SUBTYPE)):
        return None
    info = app.find("./wcpayinfo")
    if info is None:
        return None
    code = _text(info, "./paysubtype", 8)
    amount = _text(info, "./feedesc", 40).replace("￥", "¥")
    memo = _text(info, "./pay_memo", MAX_MEMO)
    if code in TRANSFER_STARTED:
        state, text = "pending", ("我向对方转账 {}，等待对方收款" if from_self else "对方向我转账 {}，等待我收款")
    elif code == "3":
        state, text = "accepted", ("我收下了对方转来的 {}" if from_self else "对方收下了我转的 {}")
    elif code == "4":
        state, text = "returned", ("我退还了对方转来的 {}" if from_self else "对方退还了我转的 {}")
    else:
        state, text = "other", "转账 {}"
    line = "[转账] " + text.format(amount or "（金额未知）") + (f"，附言：{memo}" if memo else "")
    return {"state": state, "amount": amount, "memo": memo, "text": line}


RED_PACKET_SUBTYPE = 2001


def red_packet_metadata(local_type, content):
    """Bounded display fields of a WeChat red packet, without amount or receipt state."""
    if not isinstance(local_type, int) or local_type & 0xFFFFFFFF != 49 or local_type >> 32 not in (0, RED_PACKET_SUBTYPE):
        return None
    app = _appmsg(content)
    if app is None:
        return None
    subtype = _text(app, "./type", 17)
    if subtype:
        if (len(subtype) > 10 or not subtype.isascii() or not subtype.isdecimal() or
                int(subtype) != RED_PACKET_SUBTYPE):
            return None
    elif local_type >> 32 != RED_PACKET_SUBTYPE:
        return None
    title = _text(app, "./title", 512)
    info = app.find("./wcpayinfo")
    greeting = (_text(info, "./sendertitle", 256) or _text(info, "./senderdes", 256)) if info is not None else ""
    return {"title": title, "greeting": greeting or title}


def pat_line(title):
    """The conversation line of a pat: WeChat's own sentence, e.g. '"A" 拍了拍我' → '[拍一拍] A 拍了拍我'."""
    sentence = (title or "").replace('"', "").replace("“", "").replace("”", "").strip()
    return "[拍一拍] " + (sentence or "对方拍了拍我")[:120]
