"""Observed message form, separately attributed to self and friend.

Copyright 2026 Know Your Friends contributors. SPDX-License-Identifier: Apache-2.0"""
import json
from statistics import median


def media(row):
    raw = row.get("raw") or {}
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = {}
    return row.get("media") or (raw.get("media") if isinstance(raw, dict) else None) or {}


def voice_label(row):
    value = media(row)
    if not isinstance(value, dict) or value.get("kind") != "voice":
        return None
    duration = value.get("durationMs")
    label = "[发送语音" + (f"，{duration / 1000:g}秒" if type(duration) is int and duration > 0 else "") + "]"
    transcript = value.get("transcript")
    if isinstance(transcript, str) and transcript.strip() and value.get("transcriptSource", "wechat") == "wechat":
        return label + "[微信转写，可能有识别误差] " + transcript.strip()
    return label + "[无转写，内容未知；仅作为表达形式证据]"


def voice_habits(rows, automatic=()):
    stats = {side: {"textMessages": 0, "voiceMessages": 0, "turns": 0, "voiceTurns": 0,
                    "transcribedVoices": 0, "examples": []} for side in ("self", "other")}
    durations = {"self": [], "other": []}
    previous, turn_voice, last_time, context = None, False, None, []
    stamps = []
    for row in rows:
        if row.get("autoReply") is True or row.get("auto_reply") in (1, True) or row.get("id") in automatic:
            previous, turn_voice = None, False
            continue
        side = row.get("side")
        if side not in stats or row.get("_senderResolved", row.get("senderResolved", True)) is not True:
            previous = None
            continue
        stamp = row.get("time", row.get("time_ms"))
        label = voice_label(row)
        text = row.get("text")
        if label is None and (row.get("kind") != "text" or not isinstance(text, str) or not text.strip()):
            previous = None
            continue
        current = stats[side]
        if side != previous or type(stamp) is int and type(last_time) is int and stamp - last_time > 300000:
            current["turns"] += 1
            turn_voice = False
        if label:
            current["voiceMessages"] += 1
            if not turn_voice:
                current["voiceTurns"] += 1
                turn_voice = True
            item = media(row)
            duration = item.get("durationMs")
            if type(duration) is int and duration > 0:
                durations[side].append(duration)
            current["transcribedVoices"] += int("[微信转写" in label)
            current["examples"].append({"id": row.get("id", row.get("msg_id")), "time": stamp,
                                        "before": context[-3:], "message": label[:300]})
            current["examples"] = current["examples"][-6:]
        else:
            current["textMessages"] += 1
        context.append({"side": side, "text": (label or text)[:200]})
        context = context[-3:]
        previous, last_time = side, stamp
        if type(stamp) is int and stamp > 0:
            stamps.append(stamp)
    for side, current in stats.items():
        total = current["textMessages"] + current["voiceMessages"]
        current["messageDenominator"] = total
        current["voiceMessageRatio"] = round(current["voiceMessages"] / total, 3) if total else None
        current["voiceTurnRatio"] = round(current["voiceTurns"] / current["turns"], 3) if current["turns"] else None
        current["medianDurationMs"] = median(durations[side]) if durations[side] else None
    return {"scope": "provided-history-only", "turnGapMs": 300000,
            "from": min(stamps) if stamps else None, "to": max(stamps) if stamps else None, **stats}
