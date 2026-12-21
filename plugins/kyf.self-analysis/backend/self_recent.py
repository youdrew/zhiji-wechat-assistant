"""本人近况: what the user has been going through lately, summarised from their own messages, for the reply.

Copyright 2026 Know Your Friends contributors. SPDX-License-Identifier: Apache-2.0"""
from __future__ import annotations

import datetime as dt
import json
import time

from self_model import json_object
from self_relationship import RelationshipCache

TZ = dt.timezone(dt.timedelta(hours=8))
WINDOW_MS = 14 * 86_400_000
REBUILD_MS = 20 * 3600_000
USABLE_MS = 3 * 86_400_000
LINE_CHARS = 120
MAX_INPUT_CHARS = 16000
SUMMARY_CHARS = 420
MIN_MESSAGES = 10
KEY = "__self__"

SYSTEM = """你根据用户本人最近两周在微信里自己发出的消息，整理本人的近况，供替本人回复好友时参考。
输入 JSON：lines 是按时间排列的本人消息（日期行标出当天，每行前面是会话名）。只看本人自己说的，看不出来就留空，不要编造，不要评价。
按时间顺序整理本人明确说过的近况：身体和健康（如睡眠、运动，只记录本人主动描述的状态，不作诊断）、工作和忙闲、近期安排、心情、最近发生的事。没有提到的留空。
只输出 JSON，不输出代码围栏：{"health":"","work":"","plans":"","mood":"","events":""}"""

FIELDS = (("health", "身体"), ("work", "工作和忙闲"), ("plans", "安排"), ("mood", "心情"), ("events", "最近的事"))


def _day(ms):
    return dt.datetime.fromtimestamp(ms / 1000, TZ).strftime("%Y-%m-%d")


def sample_lines(rows):
    """``rows`` are ``{time, chat, text}`` of the user's own messages in order; the newest that fit, dated."""
    picked, used = [], 0
    for row in reversed([row for row in rows if isinstance(row.get("text"), str) and row["text"].strip()]):
        line = f"{row.get('chat') or '会话'}：{' '.join(row['text'].split())[:LINE_CHARS]}"
        if used + len(line) > MAX_INPUT_CHARS:
            break
        picked.append((row["time"], line))
        used += len(line) + 1
    lines, day = [], None
    for when, line in reversed(picked):
        if _day(when) != day:
            day = _day(when)
            lines.append(f"[{day}]")
        lines.append(line)
    return lines


def summary_text(value):
    parts = []
    for key, label in FIELDS:
        item = value.get(key)
        if isinstance(item, str) and item.strip() and item.strip() not in ("无", "不确定", "未知"):
            parts.append(f"{label}：{item.strip()[:140]}")
    return "；".join(parts)[:SUMMARY_CHARS]


def build(models, task, rows, before_ms, step="self-recent"):
    """One model call; returns ``{"text", "builtAt", "basedOn"}`` or ``None`` when there is too little to tell."""
    rows = [row for row in rows if before_ms - WINDOW_MS <= row["time"] < before_ms]
    if len(rows) < MIN_MESSAGES:
        return None
    request = {"system": SYSTEM, "prompt": json.dumps({"lines": sample_lines(rows)}, ensure_ascii=False),
               "jsonMode": True, "maxOutputTokens": 1000, "thinking": False}
    result = models.generate(task, request, step=step)
    text = summary_text(json_object(result["text"]))
    if not text:
        return None
    return {"text": text, "builtAt": int(time.time() * 1000), "basedOn": before_ms}


class RecentCache(RelationshipCache):
    """The account's one 本人近况 under ``folder``: ``usable`` for three days, rebuilt once older than 20 hours."""

    def __init__(self, folder):
        super().__init__(folder, max_age_ms=REBUILD_MS)

    def usable(self, now_ms):
        value = self.get(KEY)
        return value["text"] if value and now_ms - int(value.get("basedOn") or 0) < USABLE_MS else None

    def stale(self, now_ms):
        return self.fresh(KEY, now_ms) is None
