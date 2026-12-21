"""Local analysis and conversation utilities.

Added 2026-12-12. Copyright 2026 Know Your Friends contributors. SPDX-License-Identifier: Apache-2.0"""
from __future__ import annotations

import json
import statistics
import time
import uuid
from pathlib import Path

from kyf_plugin import Cancelled, CoreError
from kyf_plugin.reply_plan import reply_plan

from self_contracts import MAX_SOURCES, SelfError, now_ms
from self_dsh import HARNESS_APIS, EngineError, gateway_upstream, harness_install
from self_reply_agent import ReplyAgent, ReplyTools, owner_check, percentile, to_plan
from self_retrieval import Retrieval
from self_task_router import prefetch, state_text, task_route
from self_trial import MAX_MESSAGES as MAX_PLAN_MESSAGES, AutoReply, ReplyMode, Simulation, Trial, fact_lines

REPLY_ENGINES = ("single", "agent")
AGENT_PROTOCOLS = tuple(HARNESS_APIS)
THINKING_SETTINGS = ("low", "medium", "high")
GAP_MS = 6 * 3600_000
PAGE = 200
SCAN_ROWS = 3000
RECENT_CHATS = 40


def habit_from_rows(rows):
    """How the user answers in one chat: messages and characters per reply block (blocks with AI-sent messages left out)."""
    blocks, current, previous = [], None, None
    for row in rows:
        if row.get("side") == "self":
            if current is None and previous is not None and previous.get("side") == "other" and \
                    row["time"] - previous["time"] < GAP_MS:
                current = {"count": 0, "chars": 0, "auto": False}
            if current is not None:
                current["count"] += 1
                current["chars"] += len(row.get("text") or "")
                current["auto"] |= bool(row.get("autoReply"))
        elif current is not None:
            if not current["auto"]:
                blocks.append(current)
            current = None
        previous = row
    blocks = blocks[-300:]
    counts, chars = [block["count"] for block in blocks], [block["chars"] for block in blocks]
    return {"blocks": len(blocks), "typicalCount": statistics.median(counts) if counts else None,
            "p90Count": percentile(counts, .9), "medianChars": statistics.median(chars) if chars else None,
            "p90Chars": percentile(chars, .9)}


def recency(row):
    """The newest message's ``sort_seq`` (a millisecond-scale counter) of a ``history_conversations`` row, or -1."""
    value = row.get("latest") if isinstance(row, dict) else None
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return -1
    return value[0] if isinstance(value, list) and value and type(value[0]) is int else -1


def recent_conversations(core, account, pages=20):
    """Every retained chat (private and group), the most recently active first."""
    rows, after = [], None
    for _ in range(pages):
        page = core.history_conversations(account, after=after, limit=500)
        rows += [row for row in page.get("conversations") or [] if isinstance(row, dict)]
        after = page.get("next")
        if not after:
            break
    rows.sort(key=recency, reverse=True)
    return rows


class CoreHistory:
    """``History`` over Core's projected chat history (read only)."""

    def __init__(self, core, account):
        self.core, self.account = core, account
        self._cache = {}
        self._chats = None

    def _tail(self, user, rows=SCAN_ROWS):
        if user is None:
            return []
        if user in self._cache:
            return self._cache[user]
        status = self.core.history_status(self.account, user)
        high = (status.get("watermark") or {}).get("seq")
        out = []
        if type(high) is int and high > 0:
            after = max(0, high - rows)
            while True:
                page = self.core.history_messages(self.account, user, after=after, limit=PAGE)
                batch = page.get("messages") or []
                out += [item for item in batch if type(item.get("time")) is int and item.get("side") in ("self", "other")]
                if not batch or page.get("next") is None:
                    break
                after = batch[-1]["seq"]
        self._cache[user] = out
        return out

    @staticmethod
    def _turn(item):
        return {"time": item["time"], "from": "me" if item["side"] == "self" else "friend",
                "text": (item.get("text") or "[消息]")[:1000], **({"autoReply": True} if item.get("autoReply") else {})}

    def messages(self, user, until_ms, limit, terms=(), since_ms=None):
        rows = [item for item in self._tail(user) if item["time"] < until_ms and (since_ms is None or item["time"] >= since_ms)]
        if terms:
            rows = [item for item in rows if any(term in (item.get("text") or "") for term in terms)]
        return [self._turn(item) for item in rows[-limit:]]

    def _mine(self, since_ms, until_ms, keep):
        """The user's own messages (automatic replies left out) in the most recent chats, oldest first."""
        if self._chats is None:
            self._chats = recent_conversations(self.core, self.account)[:RECENT_CHATS]
        found = []
        for chat in self._chats:
            user = chat.get("user") or chat.get("id")
            if not isinstance(user, str):
                continue
            try:
                rows = self._tail(user, rows=PAGE)
            except (CoreError, ValueError, KeyError, TypeError):
                continue
            name = chat.get("name") or chat.get("displayName") or "未命名"
            for item in rows:
                if (item["side"] == "self" and not item.get("autoReply") and since_ms <= item["time"] < until_ms
                        and keep(item.get("text") or "")):
                    found.append({"time": item["time"], "chat": ("群聊·" if user.endswith("@chatroom") else "私聊·") + name,
                                  "text": (item.get("text") or "")[:300]})
        found.sort(key=lambda item: item["time"])
        return found

    def my_messages(self, since_ms, until_ms, terms, limit):
        if not terms:
            return []
        return self._mine(since_ms, until_ms, lambda text: any(term in text for term in terms))[-limit:]

    def my_recent(self, since_ms, until_ms):
        return self._mine(since_ms, until_ms, lambda text: bool(text.strip()) and not text.startswith("["))

    def habit(self, user, before_ms):
        return habit_from_rows([item for item in self._tail(user) if item["time"] < before_ms])

    def relationship(self, user, before_ms):
        if user is None:
            return {"note": "这是聊天试用，没有选择具体好友，查不到这位好友的资料"}
        rows = [item for item in self._tail(user) if item["time"] < before_ms]
        if not rows:
            return {"note": "之前没有聊天记录"}
        recent = [item for item in rows if item["time"] >= before_ms - 30 * 86_400_000]
        return {"messagesRead": len(rows), "messagesLast30Days": len(recent),
                "myShareLast30Days": round(sum(item["side"] == "self" for item in recent) / len(recent), 2) if recent else None}


def timed_turns(turns, rows):
    """Production turns carry no times: take them from Core's history, aligned from the newest message back."""
    out = [dict(turn) for turn in turns]
    for turn, row in zip(reversed(out), reversed(rows)):
        turn["time"] = row["time"]
    fallback = now_ms()
    for turn in out:
        turn.setdefault("time", fallback)
    return out


def gateway_for(service, step, token):
    base, marker, service_id = service["url"].rpartition("/s/")
    if not marker or not base or not service_id:
        raise EngineError("engine-protocol")
    return gateway_upstream(base, service_id, step, token)


def agent_runnable(plugin):
    try:
        service = plugin.models.service()
    except Exception:  # noqa: BLE001 - the trial then reports the model error itself
        return False
    return (isinstance(service, dict) and isinstance(service.get("url"), str) and "/s/" in service["url"]
            and service.get("protocol") in AGENT_PROTOCOLS
            and harness_install(getattr(plugin, "app_root", None)) is not None)


def agent_brief(habit, relationship=None, recent_self=None, stickers=None, sticker_habit=None, voice_habits=None):
    """The ``friend`` part of the agent's first prompt: habits, the two summaries, sticker choices and voice habits."""
    brief = {"myReplyHabit": f"本人回 ta 一般 {habit.get('typicalCount') or '?'} 条、约 {habit.get('medianChars') or '?'} 字"}
    if relationship:
        brief["relationship"] = relationship
    if recent_self:
        brief["recentSelf"] = recent_self
    if stickers:
        brief["stickers"] = [{"index": index, "caption": item["caption"]} for index, item in enumerate(stickers, 1)]
        if sticker_habit:
            brief["stickerHabit"] = sticker_habit
    if voice_habits is not None:
        brief["voiceHabits"] = voice_habits
    return brief


def agent_plan(output, stickers=(), allow_voice=False, quote_targets=None):
    """The agent output as the send plugin's plan: ``reply_plan`` for the texts, then the chosen sticker last."""
    choice = output.get("sticker")
    sticker = stickers[choice - 1]["key"] if stickers and type(choice) is int and 1 <= choice <= len(stickers) else None
    if output["decision"] == "reply" and not output["messages"]:
        if sticker is None:
            raise SelfError("invalid-output", "模型未返回有效的回复计划")
        return {"messages": [{"sticker": sticker}]}
    try:
        plan = reply_plan(to_plan(output, allow_voice, quote_targets))
    except ValueError:
        raise SelfError("invalid-output", "模型未返回有效的回复计划") from None
    if sticker and plan.get("messages") and len(plan["messages"]) < MAX_PLAN_MESSAGES:
        plan["messages"].append({"sticker": sticker})
    return plan


class AgentAutoReply(AutoReply):

    agent_step = "self-auto-reply-agent"

    def __init__(self, *args, thinking="medium", **kwargs):
        super().__init__(*args, **kwargs)
        self.thinking = thinking if thinking in THINKING_SETTINGS else "medium"
        self.agent_state = {}

    def _timed(self, rows):
        return timed_turns(self.turns, rows)

    def work(self, context):
        if self.mode.group or self.mode.opener:
            return super().work(context)
        if self.relationship_cache is not None and not self.relationship:
            self.refresh_relationship(context)
        if self.recent_cache is not None:
            self.refresh_recent(context)
        try:
            return self._agent(context)
        except Cancelled:
            raise
        except (EngineError, CoreError, KeyError, ValueError, TypeError, OSError) as exc:
            if context.cancelled.is_set() or getattr(exc, "code", None) == "cancelled":
                raise Cancelled() from None
            self._set(engine="single", engineFallback=str(getattr(exc, "code", None) or type(exc).__name__)[:40])
            return super().work(context)

    def _agent(self, context):
        started = time.monotonic()
        service = self.plugin.models.service(refresh=True)
        if not isinstance(service, dict) or not isinstance(service.get("url"), str) or service.get("protocol") not in AGENT_PROTOCOLS:
            raise EngineError("engine-protocol")
        install = harness_install(getattr(self.plugin, "app_root", None))
        if install is None:
            raise EngineError("engine-missing")
        now = now_ms()
        history = CoreHistory(self.plugin.core, self.account)
        rows = history._tail(self.user)
        turns = self._timed(rows)
        images = list(self.images) if self.images and self._sees_pictures() else []
        if images:
            for index, text in self.picture_texts.items():
                if index < len(turns):
                    turns[index]["text"] = text
        retrieval = Retrieval(self.plugin.core, self.store, self.account, defer_verification=True)

        searches = []

        def search(query, only_user, limit):
            params = {"query": query[:2000], "limit": max(1, min(MAX_SOURCES, limit))}
            if only_user == "global":
                params["scope"] = "global"
            elif only_user == "contact":
                params["scope"] = "contact"
            elif only_user and self.user is not None:
                params["onlyUser"] = True
            started_search = time.monotonic()
            try:
                found = retrieval.search(params, self.user)
                return [row for row in found if retrieval.references_current([row])][:limit]
            finally:
                searches.append({"ms": round((time.monotonic() - started_search) * 1000), "mode": retrieval.mode,
                                 **getattr(retrieval, "semantic_timings", {})})

        from self_timeline import timeline_catalog
        saved = self.plugin.core.self_profile(self.account)
        profile = {key: (saved.get(key) or "")[:2000] for key in ("background", "style")}
        memories, name = [], "好友"
        if self.user is not None:
            try:
                memories = [item.get("text") or item.get("content") for item in
                            (self.plugin.core.confirmed_memories(self.account, self.user) or [])][:20]
            except (CoreError, AttributeError):
                pass
            try:
                human = self.plugin.core.human(self.account, self.user)
                name = (human.get("contact") or {}).get("name") or human.get("name") or name
            except (CoreError, AttributeError, TypeError):
                pass
        tools = ReplyTools(history, search, profile, fact_lines(self.store), timeline_catalog(self.store), self.user, name,
                           now, turns[0]["time"], memories=[item for item in memories if item], relationship=self.relationship)
        habit = tools.habit()
        brief = agent_brief(habit, self.relationship, self.recent_self, self.stickers, self.sticker_habit,
                            self.voice_habits if self.mode.voice else None)
        workdir = Path(self.plugin.data_dir) / "reply-agent"
        workdir.mkdir(parents=True, exist_ok=True)
        self.agent_state.setdefault("home", str(workdir / "dsh" / "homes" / uuid.uuid4().hex))
        agent = ReplyAgent(workdir, gateway_for(service, self.agent_step, context.token),
                           service.get("model") or "default", thinking=self.thinking, install=install,
                           context_tokens=service.get("contextTokens") if type(service.get("contextTokens")) is int else 131072,
                           force=self.forced, stickers=bool(self.stickers), voice=self.mode.voice,
                           quotes=bool(self.quote_targets),
                           owner_check=lambda turns: owner_check(self.plugin.models, context, turns, voice=self.mode.voice),
                           protocol=service["protocol"])
        self._set(phase="writing", engine="agent", thinking=self.thinking)
        route = prefetch(tools, task_route(turns))
        result = agent.run(tools, turns, now, name, brief, state_text(route, "暂无数据：个人数据中心还没有接入"),
                           cancelled=context.cancelled.is_set, state=self.agent_state, images=images)
        output = result["output"]
        self._set(engine="agent", understanding=output["understanding"], points=output["points"],
                  agentTools=[{key: item[key] for key in ("name", "ok", "ms", "error") if key in item} for item in result["tools"]],
                  agentTimings=result["timings"], rewritten=result["rewritten"], checks=result["checks"],
                  ownerCheck=result.get("ownerCheck"),
                  agentRetried=result.get("retried"),
                  agentSearches=searches[-12:],
                  agentMs=round((time.monotonic() - started) * 1000))
        if output.get("needsOwner") and output["decision"] == "skip":
            self._set(handedToOwner=True)
        return agent_plan(output, self.stickers, self.mode.voice, self.quote_targets)


TRIAL_QUOTE_ID = "{:064x}"


def trial_result(plan):
    """A reply plan in 聊天试用's shape: the texts, ``quotes`` (the quoted turn number of each text, when any quotes),"""
    if plan.get("skip") is True:
        return {"messages": [], "skip": True, "reason": str(plan.get("reason") or "")[:200]}
    messages, quotes, sticker = [], [], None
    for item in plan.get("messages") or []:
        if "sticker" in item:
            sticker = item["sticker"]
            continue
        messages.append(item["text"])
        quoted = item.get("quoteMessageId")
        quotes.append(int(quoted, 16) if quoted else None)
    result = {"messages": messages}
    if any(quoted is not None for quoted in quotes):
        result["quotes"] = quotes
    if sticker:
        result["stickerKey"] = sticker
    return result


class AgentTrial(AgentAutoReply):
    title, kind, fallback = Trial.title, Trial.kind, Trial.fallback
    task_kind = Trial.task_kind
    agent_step = "self-trial-agent"

    def __init__(self, plugin, store, account, user, turns, tags, level, stickers=None, thinking="medium",
                 reply_skip="smart", extras=None):
        self.images, self.picture_texts = [], {}
        Simulation.__init__(self, plugin, store, account, user, turns, tags, level,
                            mode=ReplyMode(real=True, send=True, quotes=True), stickers=stickers)
        self.thinking = thinking if thinking in THINKING_SETTINGS else "medium"
        self.agent_state = {}
        self.target = self.owner = self.anchor_age_ms = self.expires_at = None
        self.manual, self.allow_voice, self.voice_habits = False, False, {}
        self.reply_skip = reply_skip
        for key, value in (extras or {}).items():
            setattr(self, key, value)
        for index, turn in enumerate(self.turns, start=1):
            if turn["from"] == "friend":
                turn["quoteTurn"] = index
                self.quote_targets[index] = TRIAL_QUOTE_ID.format(index)

    def _timed(self, rows):
        now = now_ms()
        return [{**turn, "time": now} for turn in self.turns]

    def work(self, context):
        if self.user is not None:
            try:
                self.plugin.core.history_prepare(self.account, self.user)
            except Exception:  # noqa: BLE001 - the agent then reads what Core already has
                pass
        return trial_result(super().work(context))
