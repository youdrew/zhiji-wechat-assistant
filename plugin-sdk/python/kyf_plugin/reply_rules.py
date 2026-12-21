"""Local analysis and conversation utilities.

Copyright 2026 Know Your Friends contributors. SPDX-License-Identifier: Apache-2.0"""
import json

ROUND_RULES = ("本轮是好友从用户上次回复之后连续发来的全部消息，当作一个整体来答，不必逐条各回一句。"
               "先逐条判断每条来信：需回应、可合并（和同一件事的其他来信一起回应）还是可略过。"
               "明确的问题和请求都需回应，不能漏掉；问候、表情、重复或已经过时的内容可以合并或略过。"
               "一条回复可以答几点，也可以只答一点；拆成几条跟着本人平时的习惯走，"
               "不必一点一条，也不要把几件不相干的事挤进同一条。该回应的都答到了就停，不凑内容、不凑条数。")

POINT_ACTIONS = ("reply", "merge", "skip")
POINT_ACTION_TEXT = "action 取 reply（需回应）、merge（和同一件事的其他来信一起回应）或 skip（可略过）"
POINT_ACTION_ONLY = "action 只能是 reply、merge 或 skip"
ANSWERS_RULE = ("answers 列出这条回应的 turn 编号，可以是一个或几个，纯衔接的一条可以为空，但至少一条不为空；"
                "每个 reply 的编号都要写进某条的 answers。示例只示意格式，条数和每条答几点按本轮内容和本人习惯定。")
POINTS_MIN_TURNS = 2


class PointsMissed(ValueError):
    """A ``reply`` point no message answers (strict checking only)."""

    def __init__(self, turns):
        self.turns = turns
        super().__init__("标为 reply 的 turn " + "、".join(map(str, turns)) + " 没有写进任何一条的 answers，像是漏答了")


def points_format(round_turns, extra=None, rule="", skip=False, autonomous=False):
    """The JSON instruction for a numbered round (``turn`` = the conversation position)."""
    extra = extra or {}
    first, rest = round_turns[0], round_turns[1:]
    compact = {"ensure_ascii": False, "separators": (",", ":")}
    points = ",".join(json.dumps({"turn": index, "action": "reply"}, **compact) for index in round_turns)
    messages = ",".join(json.dumps({"text": text, **extra, "answers": answers}, **compact)
                        for text, answers in (("第一条回复", [first]), ("第二条回复", rest)))
    names = ["text", *extra, "answers"]
    fields = "、".join(names[:-1]) + " 和 " + names[-1] + {2: " 两个", 3: " 三个"}.get(len(names), "") + "字段"
    answers_rule = ("answers 标记每条回复对应的 turn，points 和 answers 只记录你的判断；"
                    "示例中的 action 不预设本轮结论，也不要求你回复或略过任何一条。" if autonomous else ANSWERS_RULE)
    return ("只输出 JSON：{\"points\":[" + points + "],\"messages\":[" + messages + "]}"
            + (" 或 {\"skip\":true,\"reason\":\"不发的原因\"}" if skip else "") + "，不加其他字段、围栏或解释。"
            "先写 points：conversation 里标有 turn 的本轮来信每条各列一次，" + POINT_ACTION_TEXT + "。"
            "messages 每条都必须同时有 " + fields + (("，" + rule) if rule else "") + "；" + answers_rule)


def check_points(value, round_turns, strict=True):
    """Check then drop 回复要点 from a parsed reply; returns ``(value, notes, replied)``."""
    messages = value.get("messages")
    items = [item for item in messages if isinstance(item, dict)] if isinstance(messages, list) else []
    notes, replied = [], 0
    if round_turns and value.get("skip") is not True:
        points = value.get("points")
        if (not isinstance(points, list) or any(not isinstance(point, dict) or set(point) != {"turn", "action"}
                                                or type(point["turn"]) is not int
                                                or point["action"] not in POINT_ACTIONS for point in points)
                or sorted(point["turn"] for point in points) != sorted(round_turns)):
            notes.append("points-malformed")
            points = None
        answered, answers_ok = set(), True
        for item in items:
            answers = item.get("answers")
            if not isinstance(answers, list) or any(type(turn) is not int or turn not in round_turns for turn in answers):
                answers_ok = False
                answers = []
            if item.get("quoteTurn") in round_turns and item["quoteTurn"] not in answers:
                item.pop("quoteTurn")
                notes.append("quote-dropped")
            answered.update(answers)
        if not answers_ok:
            notes.append("answers-malformed")
        if points is not None and answers_ok:
            wanted = [point["turn"] for point in points if point["action"] == "reply"]
            missing = [turn for turn in wanted if turn not in answered]
            replied = len(set(wanted) - set(missing))
            if missing:
                if strict:
                    raise PointsMissed(missing)
                notes.append("reply-missed")
    value.pop("points", None)
    for item in items:
        item.pop("answers", None)
    return value, notes, replied
