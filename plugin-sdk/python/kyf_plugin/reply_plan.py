"""Reply content shared by generation and delivery; no receiver or model settings.

Copyright 2026 Know Your Friends contributors. SPDX-License-Identifier: Apache-2.0"""
import re
import unicodedata


MAX_SKIP_REASON = 60


class ReplyCheckError(ValueError):
    """A fixed reason the writer can use to replace the entire draft."""


_CONTROL_FIELD = re.compile(
    r"""(?:[{,]["']?|["'])(?:text|voice|sendasvoice|quoteturn|quotemessageid|messages|sticker|"""
    r"""decision|understanding|needsowner|friendintent|openquestions|friendguesses|whoowes|selfsaid|points|tool_calls)["']?:"""
    r"""|["']role["']:["'](?:system|assistant|tool|developer)["']""")
_INTERNAL = re.compile(
    r"</?(?:think|thinking|tool_call|tool_response|system)>|<\|im_(?:start|end)\|>|mcp__reply__|"
    r"你是用户本人的微信回复代理|最后只输出一个json对象|(?:systemprompt|系统提示词|系统指令):|"
    r"上一轮未通过发送前检查,整轮作废|按同样的格式重新输出完整的json")
_AUTHOR_CLAIM = re.compile(
    r"这(?:[句条段个](?:话|消息|语音)?)?(?:真|就)?是(?:我?本人(?:亲自|自己|手动)?|我亲自)(?:发|打|写|录)的(?![吗么?])")


def check_reply_texts(texts):
    """Reject the whole batch, including markers split across lines or bubbles."""
    text = unicodedata.normalize("NFKC", "".join(texts)).lower()
    text = re.sub(r"[\s\\\u200b-\u200f\ufeff]+", "", text).translate(str.maketrans("“”‘’", "\"\"''"))
    if _CONTROL_FIELD.search(text):
        raise ReplyCheckError("正文混入了回复控制字段，消息对象不能编码成字符串")
    if _INTERNAL.search(text):
        raise ReplyCheckError("正文混入了内部指令、思考或工具标记")
    if _AUTHOR_CLAIM.search(text):
        raise ReplyCheckError("不能声称这条自动回复是本人亲自发的")


def skip_reason(value):
    if not isinstance(value, str):
        return None
    text = " ".join("".join(" " if ord(char) < 32 else char for char in value).split())
    return text[:MAX_SKIP_REASON] or None


def reply_plan(value):
    if not isinstance(value, dict):
        raise ValueError("invalid reply plan")
    if value.get("skip") is True and set(value) <= {"skip", "reason"}:
        reason = skip_reason(value.get("reason"))
        return {"skip": True, **({"reason": reason} if reason else {})}
    if set(value) == {"text"}:
        value = {"messages": [{"text": value["text"], "sendAsVoice": False}]}
    messages = value.get("messages")
    if set(value) != {"messages"} or not isinstance(messages, list) or not messages:
        raise ValueError("invalid reply plan")
    result = []
    stickers = 0
    for item in messages:
        if isinstance(item, dict) and set(item) == {"sticker"}:
            if not isinstance(item["sticker"], str) or not re.fullmatch(r"[a-f0-9]{32}", item["sticker"]) or stickers:
                raise ValueError("invalid reply sticker")
            stickers += 1
            result.append({"sticker": item["sticker"]})
            continue
        if isinstance(item, dict) and set(item) == {"text"}:
            item = {**item, "sendAsVoice": False}
        if (not isinstance(item, dict) or set(item) - {"text", "sendAsVoice", "quoteMessageId"}
                or not {"text", "sendAsVoice"} <= set(item)
                or type(item["sendAsVoice"]) is not bool or not isinstance(item["text"], str)
                or not item["text"].strip() or any(ord(char) < 32 for char in item["text"].strip())):
            raise ValueError("invalid reply message")
        message = {"text": item["text"].strip(), "sendAsVoice": item["sendAsVoice"]}
        if "quoteMessageId" in item:
            target = item["quoteMessageId"]
            if item["sendAsVoice"] or not isinstance(target, str) or not re.fullmatch(r"[a-f0-9]{64}", target):
                raise ValueError("invalid reply quote")
            message["quoteMessageId"] = target
        result.append(message)
    check_reply_texts(item["text"] for item in result if "text" in item)
    return {"messages": result}
