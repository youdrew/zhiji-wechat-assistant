"""关系概况: what a friend is to the user and how the two talk, summarised from their chat for the reply.

Copyright 2026 Know Your Friends contributors. SPDX-License-Identifier: Apache-2.0"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import threading
import time
from pathlib import Path

from self_model import json_object

TZ = dt.timezone(dt.timedelta(hours=8))
MAX_AGE_MS = 7 * 86_400_000
RECENT_LINES = 220
EARLY_LINES = 60
LINE_CHARS = 120
MAX_INPUT_CHARS = 14000
SUMMARY_CHARS = 420
MIN_MESSAGES = 20

SYSTEM = """你根据用户本人和一位微信好友的私聊记录，概括两人的关系，供替本人回复这位好友时把握语气和分寸。
输入 JSON：friend 是好友的备注名；stats 是聊天统计；lines 是按时间排列的聊天片段（日期行标出当天，“本人”是用户自己，“本人(自动)”是自动回复替本人发的，不代表本人）。
只根据聊天内容判断，看不出来就写“不确定”，不要编造经历和事实，不要评价人品。
只输出 JSON，不输出代码围栏：{"relation":"两人是什么关系（如同事、同学、恋人、暧昧对象、家人、好朋友、普通朋友、工作往来、服务关系），附一句依据","closeness":"亲近程度","howWeTalk":"平时怎么聊：称呼、玩笑尺度、谁更主动、常用的语气","myStance":"本人对ta一般是什么态度、怎么回应","topics":["常聊的话题，最多5个"],"cautions":"回复时要注意的分寸，没有就空"}"""

FIELDS = (("relation", "关系"), ("closeness", "亲近程度"), ("howWeTalk", "相处方式"), ("myStance", "本人的态度"),
          ("topics", "常聊"), ("cautions", "分寸"))


def _day(ms):
    return dt.datetime.fromtimestamp(ms / 1000, TZ).strftime("%Y-%m-%d")


def sample_lines(rows):
    """``rows`` are ``{time, from ("me"/"friend"), text, autoReply?}`` in order; returns the dated lines the model reads."""
    rows = [row for row in rows if isinstance(row.get("text"), str) and row["text"].strip()]
    recent = rows[-RECENT_LINES:]
    older = rows[:-RECENT_LINES] if len(rows) > RECENT_LINES else []
    step = max(1, len(older) // EARLY_LINES) if older else 1
    picked = older[::step][-EARLY_LINES:] + recent
    lines, day = [], None
    for row in picked:
        if _day(row["time"]) != day:
            day = _day(row["time"])
            lines.append(f"[{day}]")
        who = "好友" if row["from"] == "friend" else ("本人(自动)" if row.get("autoReply") else "本人")
        lines.append(f"{who}：{row['text'].strip()[:LINE_CHARS]}")
    while lines and len("\n".join(lines)) > MAX_INPUT_CHARS:
        lines.pop(0)
    return lines


def stats(rows, before_ms):
    if not rows:
        return {}
    recent = [row for row in rows if row["time"] >= before_ms - 30 * 86_400_000]
    return {"firstChat": _day(rows[0]["time"]), "messagesTotal": len(rows), "messagesLast30Days": len(recent),
            "myShareLast30Days": round(sum(row["from"] == "me" for row in recent) / len(recent), 2) if recent else None}


def summary_text(value):
    parts = []
    for key, label in FIELDS:
        item = value.get(key)
        if isinstance(item, list):
            item = "、".join(str(part) for part in item if part)[:80]
        if isinstance(item, str) and item.strip():
            parts.append(f"{label}：{item.strip()[:120]}")
    return "；".join(parts)[:SUMMARY_CHARS]


def build(models, task, name, rows, before_ms, step="self-relationship"):
    """One model call; returns ``{"text", "builtAt", "basedOn"}`` or ``None`` when the chat is too short to tell."""
    rows = [row for row in rows if row["time"] < before_ms]
    if len(rows) < MIN_MESSAGES:
        return None
    payload = {"friend": name, "stats": stats(rows, before_ms), "lines": sample_lines(rows)}
    request = {"system": SYSTEM, "prompt": json.dumps(payload, ensure_ascii=False), "jsonMode": True,
               "maxOutputTokens": 1200, "thinking": False}
    result = models.generate(task, request, step=step)
    text = summary_text(json_object(result["text"]))
    if not text:
        return None
    return {"text": text, "builtAt": int(time.time() * 1000), "basedOn": before_ms}


class RelationshipCache:
    """One summary per friend under ``folder``; ``fresh`` is younger than ``max_age_ms`` (a week by default)."""

    def __init__(self, folder, max_age_ms=MAX_AGE_MS):
        self.folder = Path(folder)
        self.max_age_ms = max_age_ms
        self.lock = threading.Lock()
        self.building = set()

    def _path(self, user):
        return self.folder / (hashlib.sha256(user.encode("utf-8")).hexdigest()[:32] + ".json")

    def get(self, user):
        try:
            value = json.loads(self._path(user).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return value if isinstance(value, dict) and isinstance(value.get("text"), str) else None

    def fresh(self, user, now_ms):
        value = self.get(user)
        return value if value and now_ms - int(value.get("basedOn") or 0) < self.max_age_ms else None

    def put(self, user, value):
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self._path(user)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        temp.replace(path)

    def claim(self, user):
        """True for the one caller that should rebuild ``user`` now."""
        with self.lock:
            if user in self.building:
                return False
            self.building.add(user)
            return True

    def release(self, user):
        with self.lock:
            self.building.discard(user)
