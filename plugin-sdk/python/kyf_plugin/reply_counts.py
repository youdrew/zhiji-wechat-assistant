"""How many messages the user sends per reply, and the cap a generated reply is held to.

Copyright 2026 Know Your Friends contributors. SPDX-License-Identifier: Apache-2.0"""
from collections import Counter

GAP_MS = 30 * 60 * 1000
MAX_COUNT = 6
MIN_HABIT_TURNS = 5
DEFAULT_COUNTS = (1, 1, 2)
HABIT_PERCENTILE = 75


def reply_counts(rows, time_key="time_ms"):
    """How many messages I sent each time I answered the friend within ``GAP_MS`` (capped at ``MAX_COUNT``)."""
    blocks, current, barrier = [], None, False
    for row in rows:
        when = row.get(time_key)
        if row.get("side") not in ("self", "other") or type(when) is not int or when <= 0:
            if current is not None:
                blocks.append(current)
                current = None
            barrier = True
            continue
        automatic = row["side"] == "self" and (row.get("autoReply") is True or row.get("auto_reply") in (1, True))
        if current is not None and current["side"] == row["side"]:
            current["count"] += 1
            current["last"] = when
            current["automatic"] |= automatic
            continue
        if current is not None:
            blocks.append(current)
        current = {"side": row["side"], "count": 1, "first": when, "last": when, "after_barrier": barrier,
                   "automatic": automatic}
        barrier = False
    if current is not None:
        blocks.append(current)
    return [min(MAX_COUNT, block["count"]) for position, block in enumerate(blocks)
            if position and block["side"] == "self" and blocks[position - 1]["side"] == "other"
            and not block["after_barrier"] and not block["automatic"] and 0 <= block["first"] - blocks[position - 1]["last"] <= GAP_MS]


def typical(counts):
    """The ``HABIT_PERCENTILE`` count by nearest rank; ``DEFAULT_COUNTS``'s without counts."""
    ordered = sorted(min(MAX_COUNT, max(1, int(count))) for count in (counts or DEFAULT_COUNTS))
    rank = max(1, -(-HABIT_PERCENTILE * len(ordered) // 100))
    return ordered[rank - 1]


def count_shares(counts):
    """``1 条 55%、2 条 30%、3 条及以上 15%``: the habit as one short phrase, three or more pooled."""
    tally = Counter(min(count, 3) for count in counts)
    return "、".join("%s %d%%" % ("%d 条" % key if key < 3 else "3 条及以上", round(100 * tally[key] / len(counts)))
                    for key in sorted(tally))


def cap(usual, replied=0):
    """The hard cap after generation: the habit's typical count, raised to the distinct ``reply`` points"""
    return min(MAX_COUNT, max(1, usual, replied))
