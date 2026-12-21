"""聊天试用 reply jobs, synthetic data and a fake model only.

Copyright 2026 Know Your Friends contributors. SPDX-License-Identifier: Apache-2.0"""
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "plugin-sdk/python"), str(ROOT / "plugins/kyf.self-analysis/backend"),
                str(ROOT / "plugins/kyf.self-analysis/tests")]
from kyf_plugin import CoreError, ModelError
from self_contracts import SelfError
from self_persona import PersonaStore
from self_retrieval import Retrieval
from self_reply_simulation import PRIVATE_DIALOGUE, contact_memories
from self_profile_corpus import _plain as profile_message
from self_samples import _plain as reply_sample_message
from self_service import Service
import self_trial
from self_trial import (AutoReply, MAX_MESSAGES, MAX_TURNS, MESSAGE_CHARS, TURN_CHARS, auto_conversation,
                        conversation, count_habit, fit, fit_plan, focus, friend_counts, parse, parse_route, query,
                        with_round)
from self_values import ValuesStore
from self_timeline_store import TimelineStore
from kyf_plugin.reply_rules import ROUND_RULES
from test_draft import Models, Plugin
from test_self_analysis import BASE, Core, dialogue

REPLY = json.dumps({"messages": ["好呀", "周六中午行不"]}, ensure_ascii=False)


def rounded(turns):
    """聊天试用 and 回复调研 mark the friend's trailing messages as the round."""
    return with_round([dict(turn) for turn in turns])


class TrialTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.core = Core({"friend-a": dialogue(prefix="好呀"), "friend-b": dialogue(topic="帮我看下作业", prefix="晚点看")})
        self.models = Models([REPLY])
        self.plugin = Plugin(core=self.core, data_dir=Path(self.temp.name), models=self.models, tasks=[], threads=[])
        self.service = Service(self.plugin)
        self.account = self.core.account
        count = mock.patch("self_trial.count_habit", return_value={"typical": 2, "source": "samples", "line": None})
        self.count = count.start()
        self.addCleanup(count.stop)

    def tearDown(self):
        self.service.close()
        self.temp.cleanup()

    def build(self):
        self.service.build(self.account, "incremental")
        _, worker = self.service.accounts[self.account]
        worker.thread.join(5)

    def finish(self):
        for thread in self.plugin.threads:
            thread.join(5)
        return self.service.reply_status(self.account)

    def test_reply_uses_profile_and_retrieved_own_replies_and_returns_its_sources(self):
        self.build()
        turns = [{"from": "friend", "text": "在吗"}, {"from": "me", "text": "在的"},
                 {"from": "friend", "text": "周末一起吃饭吗"}]
        started = self.service.reply(self.account, {"messages": turns})
        self.assertEqual(started["state"], "running")
        self.assertEqual(self.plugin.tasks, [{"account": self.account, "user": None, "kind": "interactive",
                                              "title": "聊天试用"}])
        status = self.finish()
        self.assertEqual(status["state"], "done", status)
        self.assertEqual(status["result"], {"messages": ["好呀", "周六中午行不"]})
        request = self.models.requests[0]
        self.assertEqual(request["step"], "self-trial")
        self.assertTrue(request["jsonMode"])
        self.assertNotIn("thinking", request["options"], "the reply keeps the model's own reasoning")
        self.assertEqual(request["options"]["maxOutputTokens"], 8192)
        prompt = request["prompt"]
        self.assertEqual(prompt["conversation"], rounded(turns))
        self.assertEqual(prompt["profile"], {"background": "不应进入风格上下文的背景", "style": "自然简短"})
        self.assertTrue(prompt["examples"], "retrieved own replies are passed as examples")
        self.assertTrue(all(set(row) == {"time", "context", "reply"} for row in prompt["examples"]))
        self.assertTrue(all(len(row["time"]) == 10 for row in prompt["examples"]))
        self.assertEqual((prompt["facts"], prompt["tags"]), ([], []), "nothing analysed yet, nothing claimed")
        self.assertTrue(any(row["reply"].startswith("好呀") for row in prompt["examples"]))
        self.assertEqual([row["reply"] for row in status["sources"]], [row["reply"] for row in prompt["examples"]])
        self.assertTrue(all(isinstance(row["id"], str) and row["name"] for row in status["sources"]))
        self.assertEqual(self.core.version, 1, "trial never saves the Core-owned profile")

    def test_the_code_sets_the_bubble_count_and_the_model_cannot_exceed_it(self):
        self.build()
        self.models.replies = [json.dumps({"messages": ["哈哈哈", "这题太难了", "你先说"]}, ensure_ascii=False)]
        self.count.return_value = {"typical": 1, "source": "samples", "line": "本人在相近情境的 3 次历史回复里一次发：1 条 100%"}
        self.service.reply(self.account, {"messages": [{"from": "friend", "text": "周末一起吃饭吗"}]})
        status = self.finish()
        self.assertEqual(status["state"], "done", status)
        self.assertEqual(self.models.requests[-1]["prompt"]["count"], 1)
        self.assertEqual(self.models.requests[-1]["prompt"]["countHabit"], "本人在相近情境的 3 次历史回复里一次发：1 条 100%")
        self.assertEqual(status["result"], {"messages": ["哈哈哈 这题太难了 你先说"]})
        self.assertEqual([row["reply"] for row in self.count.call_args.args[4]],
                         [row["reply"] for row in self.models.requests[-1]["prompt"]["examples"]])

    def test_reply_knows_the_analysed_self_and_retrieves_for_the_last_question_first(self):
        self.build()
        store, _ = self.service.accounts[self.account]
        persona, values = PersonaStore(store), ValuesStore(store)
        with store.lock, store.db:
            store.db.execute("INSERT INTO persona_ai VALUES(?,?,?)",
                             ("mbti", json.dumps({"text": "ENFP", "confidence": "本人自述"}), None))
            store.db.execute("INSERT INTO persona_ai VALUES(?,?,?)",
                             ("big5_e", None, json.dumps({"text": "偏外向，和熟人聊得多", "confidence": "有一定依据"})))
            store.db.execute("INSERT INTO values_ai VALUES(?,?,?)",
                             ("love", None, json.dumps({"text": "看重长期陪伴", "confidence": "把握较低"})))
        persona.edit("big5_o", "喜欢尝试新东西", persona.meta("version", 0))
        _, tags = self.service._tags(self.account)
        tags.edit("add", "健身", "运动健身")
        turns = [{"from": "friend", "text": "周末一起吃饭吗"}, {"from": "me", "text": "好呀"},
                 {"from": "friend", "text": "帮我看下作业"}]
        with mock.patch.object(Retrieval, "search", autospec=True, side_effect=Retrieval.search) as search:
            self.service.reply(self.account, {"messages": turns})
            self.assertEqual(self.finish()["state"], "done")
        queries = [call.args[1]["query"] for call in search.call_args_list]
        self.assertEqual(queries, ["对方：帮我看下作业", "对方：周末一起吃饭吗\n本人：好呀\n对方：帮我看下作业"])
        prompt = self.models.requests[0]["prompt"]
        self.assertTrue(prompt["examples"][0]["reply"].startswith("晚点看"), prompt["examples"])
        self.assertLessEqual(len(prompt["examples"]), 8)
        self.assertEqual(len({row["context"] + row["reply"] for row in prompt["examples"]}), len(prompt["examples"]))
        self.assertEqual(prompt["facts"], ["MBTI（自述）：ENFP", "性格·开放性（本人补充）：喜欢尝试新东西",
                                           "性格·外向性（推测，有一定依据）：偏外向，和熟人聊得多",
                                           "三观·感情观（推测，把握较低）：看重长期陪伴"])
        self.assertEqual(prompt["tags"], ["运动健身：健身"])

    def test_reply_depth_from_the_plugin_settings_sets_how_much_is_read_and_researched(self):
        self.build()
        turns = [{"from": "friend", "text": "周末一起吃饭吗"}, {"from": "me", "text": "好呀"},
                 {"from": "friend", "text": "帮我看下作业"}]
        self.core.plugin_settings = {"analysisDepth": "deep", "replyDepth": "basic", "analysisGrain": "6"}
        with mock.patch.object(Retrieval, "search", autospec=True, side_effect=Retrieval.search) as search:
            self.service.reply(self.account, {"messages": turns})
            self.assertEqual(self.finish()["state"], "done")
        basic = self.models.requests[-1]
        self.assertEqual((basic["step"], basic["options"]["thinking"], basic["options"]["maxOutputTokens"]),
                         ("self-trial", False, 1024))
        self.assertLessEqual(len(basic["prompt"]["examples"]), 4)
        self.assertTrue(all(call.args[1]["limit"] == 4 for call in search.call_args_list))
        self.assertEqual(self.service.reply_status(self.account)["depth"], "basic")

        self.core.plugin_settings = {"analysisDepth": "deep", "replyDepth": "deep", "analysisGrain": "6"}
        self.models.replies = [json.dumps({"queries": ["晚点看", " 晚点看 ", "作业", 3]}, ensure_ascii=False), REPLY]
        before = len(self.models.requests)
        with mock.patch.object(Retrieval, "search", autospec=True, side_effect=Retrieval.search) as search:
            self.service.reply(self.account, {"messages": turns})
            status = self.finish()
        self.assertEqual(status["state"], "done", status)
        plan, final = self.models.requests[before:]
        self.assertEqual((plan["step"], plan["options"]["thinking"]), ("self-trial-plan", False))
        self.assertEqual(plan["prompt"]["conversation"], rounded(turns))
        self.assertEqual(status["queries"], ["晚点看", "作业"], "planned lookups are cleaned and deduplicated")
        queries = [call.args[1]["query"] for call in search.call_args_list]
        self.assertEqual(queries, ["对方：帮我看下作业", "晚点看", "作业", "对方：周末一起吃饭吗\n本人：好呀\n对方：帮我看下作业"])
        self.assertEqual(final["step"], "self-trial")
        self.assertNotIn("thinking", final["options"])
        self.assertLessEqual(len(final["prompt"]["examples"]), 16)
        self.assertEqual(len({row["id"] for row in status["sources"]}), len(status["sources"]))

        self.models.replies = [ModelError("invalid-output", "坏"), ModelError("invalid-output", "坏"),
                               ModelError("invalid-output", "坏"), REPLY]
        self.service.reply(self.account, {"messages": turns})
        status = self.finish()
        self.assertEqual((status["state"], status["queries"]), ("done", []), status)

        with self.assertRaises(SelfError) as caught:
            self.service.reply(self.account, {"messages": turns, "depth": "extreme"})
        self.assertEqual(caught.exception.code, "invalid-request")

    def test_auto_routes_depth_and_researches_the_timeline_for_personal_questions(self):
        self.build()
        store, _ = self.service.accounts[self.account]
        TimelineStore(store)
        with store.lock, store.db:
            store.db.execute("INSERT INTO timeline_tracks(name,builtin,position,visible) VALUES('经历',1,0,1)")
            store.db.execute("INSERT INTO timeline_events(id,title,track,start_ms,precision) "
                             "VALUES('e1','开始备考雅思','经历',?,'day')", (BASE + 5000,))
        self.core.plugin_settings = {"analysisDepth": "deep", "replyDepth": "auto", "analysisGrain": "6"}
        turns = [{"from": "friend", "text": "周末一起吃饭吗"}, {"from": "me", "text": "好呀"},
                 {"from": "friend", "text": "你未来的打算是什么？"}]
        route = json.dumps({"depth": "deep", "research": {"events": ["e1", "ghost"], "periods": [],
                                                          "queries": ["备考雅思", " 最近打算 "]}}, ensure_ascii=False)
        self.models.replies = [route, REPLY]
        before = len(self.models.requests)
        with mock.patch.object(Retrieval, "search", autospec=True, side_effect=Retrieval.search) as search:
            self.service.reply(self.account, {"messages": turns})
            status = self.finish()
        self.assertEqual(status["state"], "done", status)
        routing, final = self.models.requests[before:]
        self.assertEqual((routing["step"], routing["jsonMode"], routing["options"]["thinking"],
                          routing["options"]["maxOutputTokens"]), ("self-trial-route", True, False, 512))
        self.assertEqual(routing["prompt"]["conversation"], rounded(turns))
        self.assertEqual([row["id"] for row in routing["prompt"]["timeline"]["events"]], ["e1"],
                         "only catalogued ids exist; the ghost id is dropped later")
        self.assertEqual((final["step"], final["options"]["maxOutputTokens"]), ("self-trial", 8192))
        facts = final["prompt"]["facts"]
        self.assertEqual(len(facts), 1)
        self.assertTrue(facts[0].startswith("时间线·") and facts[0].endswith("：开始备考雅思"), facts)
        self.assertEqual((status["depth"], status["research"], status["queries"]), ("deep", 1, ["备考雅思", "最近打算"]))
        self.assertEqual([call.args[1]["query"] for call in search.call_args_list],
                         ["对方：你未来的打算是什么？", "备考雅思", "最近打算",
                          "对方：周末一起吃饭吗\n本人：好呀\n对方：你未来的打算是什么？"])

        self.models.replies = [json.dumps({"depth": "basic", "research": {"events": [], "periods": [], "queries": []}},
                                          ensure_ascii=False), REPLY]
        self.service.reply(self.account, {"messages": [{"from": "friend", "text": "你的账号密码是多少啊"}]})
        status = self.finish()
        self.assertEqual((status["state"], status["depth"], status["research"]), ("done", "basic", 0), status)
        final = self.models.requests[-1]
        self.assertEqual(final["prompt"]["facts"], [])
        self.assertLessEqual(len(final["prompt"]["examples"]), 4)

        self.models.replies = [route, REPLY]
        self.service.reply(self.account, {"messages": turns, "beforeTimeMs": BASE + 1000})
        status = self.finish()
        self.assertEqual(status["state"], "done", status)
        self.assertEqual(self.models.requests[-2]["prompt"]["timeline"], {"events": [], "periods": []})
        self.assertEqual((status["depth"], status["research"]), ("deep", 0))

        self.models.replies = [ModelError("invalid-output", "坏")] * 3 + [REPLY]
        self.service.reply(self.account, {"messages": [{"from": "friend", "text": "你未来的打算是什么？"}]})
        status = self.finish()
        self.assertEqual((status["state"], status["depth"], status["research"]), ("done", "standard", 0), status)

    def test_simulation_researches_a_real_round_with_the_same_friend_first(self):
        self.build()
        turns = [{"from": "me", "text": "在的"}, {"from": "friend", "text": "周末一起吃饭吗"},
                 {"from": "friend", "text": "去吃火锅"}]
        route = json.dumps({"depth": "standard", "research": {"events": [], "periods": [], "queries": []}})
        self.models.replies = [route, REPLY]
        with mock.patch.object(Retrieval, "search", autospec=True, side_effect=Retrieval.search) as search:
            started = self.service.simulate(self.account, "friend-a", {"messages": turns, "depth": "auto"})
            for thread in self.plugin.threads:
                thread.join(5)
        status = self.service.simulate_status(self.account, "friend-a", {"id": started["id"]})
        self.assertEqual(status["state"], "done", status)
        self.assertEqual(status["result"], {"messages": ["好呀", "周六中午行不"], "timeline": []})
        self.assertEqual(self.plugin.tasks[-1], {"account": self.account, "user": None, "kind": "background",
                                                 "title": "回复调研"})
        routing, final = self.models.requests[-2:]
        for request in (routing, final):
            self.assertIn("真实发出的消息", request["system"])
            self.assertNotIn("试用中生成", request["system"])
        self.assertIn(ROUND_RULES, final["system"])
        self.assertIn("round=true 标记本轮来信", routing["system"])
        first = search.call_args_list[0]
        self.assertEqual((first.args[1].get("onlyUser"), first.args[2]), (True, "friend-a"),
                         "the same friend is searched first")
        self.assertTrue(final["prompt"]["examples"])
        with self.assertRaises(SelfError):
            self.service.simulate_status(self.account, "friend-b", {"id": started["id"]})
        with self.assertRaises(SelfError):
            self.service.simulate(self.account, "room@chatroom", {"messages": turns})
        self.assertEqual(self.service.reply_status(self.account), {"state": "idle"})

    def test_only_user_retrieval_lifts_the_two_per_contact_cap(self):
        self.core.live["friend-a"] = dialogue(count=6)
        self.build()
        store, _ = self.service.accounts[self.account]
        retrieval = Retrieval(self.core, store, self.account)
        own = retrieval.search({"query": "对方：周末一起吃饭", "limit": 5, "onlyUser": True}, "friend-a")
        self.assertGreater(len(own), 2)
        self.assertTrue(all(row["user"] == "friend-a" for row in own))
        mixed = retrieval.search({"query": "对方：周末一起吃饭", "limit": 5}, "friend-a")
        self.assertLessEqual(sum(row["user"] == "friend-a" for row in mixed), 2)

    def test_retrieval_scope_contact_and_global_are_explicit(self):
        self.build()
        store, _ = self.service.accounts[self.account]
        retrieval = Retrieval(self.core, store, self.account)
        contact = retrieval.search({"query": "周末一起吃饭", "scope": "contact", "limit": 5}, "friend-a")
        self.assertTrue(all(row["user"] == "friend-a" for row in contact))
        global_rows = retrieval.search({"query": "作业", "scope": "global", "limit": 5}, "friend-a")
        self.assertTrue(global_rows)
        self.assertTrue(all(row["user"] == "friend-b" and not row["sameContact"] for row in global_rows))
        with self.assertRaises(SelfError):
            retrieval.search({"query": "周末", "scope": "everything"}, "friend-a")
        with mock.patch("self_retrieval.recall", return_value={"ids": [], "scores": {}, "used": False,
                                                               "partial": False, "scanned": 0, "timings": {}}) as semantic:
            retrieval.search({"query": "作业", "scope": "global", "limit": 5}, "friend-a")
        self.assertIsNone(semantic.call_args.args[6])
        self.assertIsNone(semantic.call_args.args[7])


    def test_memory_service_temporarily_unavailable_or_account_changed(self):
        self.build()
        self.models.replies = [REPLY]
        failures = [CoreError(503, "data-busy", "稍后重试"), CoreError(409, "account-changed", "账号已经变化")]
        with mock.patch.object(self.core, "confirmed_memories", side_effect=failures):
            params = {"messages": [{"from": "friend", "text": "一起喝点什么？"}], "depth": "basic"}
            for state in ("done", "error"):
                job = self.service.simulate(self.account, "friend-a", params)
                self.finish()
                self.assertEqual(self.service.simulate_status(self.account, "friend-a", {"id": job["id"]})["state"], state)
        self.assertEqual(len(self.models.requests), 1)
        self.assertNotIn("contactMemories", self.models.requests[0]["prompt"])

    def test_unrelated_private_preferences_are_not_generic_topic_starters(self):
        hobby = {"id": "hobby", "text": "喜欢做陶杯", "tags": ["爱好"], "status": "confirmed"}
        boundary = {**hobby, "id": "boundary", "text": "希望独处时留点空间", "tags": ["边界", "爱好"]}
        with mock.patch.object(self.core, "confirmed_memories", return_value=[boundary, hobby]) as read:
            for question, expected in (("嗯嗯", []), ("你来找个话题吧", [{"text": hobby["text"]}])):
                turns = [{"from": "friend", "text": question}]
                self.assertEqual(contact_memories(self.core, self.account, "friend-a", turns), expected)
            read.reset_mock()
            self.assertEqual(contact_memories(self.core, self.account, "room@chatroom", turns), [])
            read.assert_not_called()


    PICTURE = {"mime": "image/png", "data": "iVBORw0KGgo="}
    STICKER = [{"from": "friend", "text": "[表情「晚安」，画面见附图1]", "target": True}]


    ROUND = [{"from": "me", "text": "在吗"},
             {"from": "friend", "text": "在", "round": True},
             {"from": "friend", "text": "周六几点见", "round": True, "quoteMessageId": "a" * 64},
             {"from": "friend", "text": "那部电影你看了没", "round": True, "target": True}]

    @staticmethod
    def _points(messages, actions=("skip", "reply", "reply")):
        return json.dumps({"points": [{"turn": turn, "action": action} for turn, action in zip((2, 3, 4), actions)],
                           "messages": messages}, ensure_ascii=False)

    def _auto_requests(self):
        return [item for item in self.models.requests if item["step"] == "self-auto-reply"]


    def test_auto_reply_points_with_broken_format_are_repaired_and_sent(self):
        valid = {"text": "好", "sendAsVoice": False, "answers": [3, 4]}
        cases = [
            ("points-malformed", json.dumps({"points": [{"turn": 3, "action": "reply"}], "messages": [valid]})),
            ("points-malformed", json.dumps({"messages": [{"text": "好", "sendAsVoice": False}]})),
            ("points-malformed", self._points([valid], actions=("skip", "reply", "later"))),
            ("answers-malformed", self._points([{"text": "好", "sendAsVoice": False}])),
            ("answers-malformed", self._points([{**valid, "answers": [1, 3, 4]}])),
            ("quote-dropped", self._points([{**valid, "answers": [4], "quoteTurn": 3},
                                            {"text": "嗯", "sendAsVoice": False, "answers": [3]}])),
        ]
        params = {"messageId": "trigger", "messages": self.ROUND}
        for note, reply in cases:
            job = AutoReply(self.plugin, None, self.account, "friend-a", auto_conversation(params, False), None,
                            "basic", "trigger", "execution")
            with self.subTest(reply=reply):
                value = job._reply_points(json.loads(reply))
                self.assertIn(note, job.data["pointNotes"])
                self.assertTrue(all(set(item) <= {"text", "sendAsVoice", "quoteTurn"} for item in value["messages"]))
                self.assertNotIn("points", value)
        missed = self._points([{**valid, "answers": [3]}])
        job = AutoReply(self.plugin, None, self.account, "friend-a", auto_conversation(params, False), None,
                        "basic", "trigger", "execution")
        with self.assertRaises(SelfError) as error:
            job._reply_points(json.loads(missed))
        self.assertIn("像是漏答了", error.exception.message)
        self.assertEqual(job._reply_points(json.loads(missed), strict=False)["messages"], [{"text": "好", "sendAsVoice": False}])
        self.assertIn("reply-missed", job.data["pointNotes"])

    def test_auto_reply_points_still_quote_an_earlier_friend_message_outside_the_round(self):
        turns = [{"from": "friend", "text": "我下周去杭州", "quoteMessageId": "b" * 64},
                 {"from": "me", "text": "好呀"}] + self.ROUND[1:]
        params = {"messageId": "trigger", "messages": turns}
        job = AutoReply(self.plugin, None, self.account, "friend-a", auto_conversation(params, False), None, "basic",
                        "trigger", "execution")
        self.assertEqual(job.round_turns, [3, 4, 5])
        value = job._reply_points({"points": [{"turn": 3, "action": "skip"}, {"turn": 4, "action": "reply"},
                                              {"turn": 5, "action": "reply"}],
                                   "messages": [{"text": "杭州那边记得带伞", "sendAsVoice": False, "answers": [4, 5],
                                                 "quoteTurn": 1}]})
        self.assertEqual(value, {"messages": [{"text": "杭州那边记得带伞", "sendAsVoice": False, "quoteTurn": 1}]})


    def test_trial_returns_only_the_selected_local_sticker_key(self):
        self.build()
        self.models.replies = ['{"messages":[],"sticker":2}']
        items = [{"key": "a" * 32, "caption": "庆祝"}, {"key": "b" * 32, "caption": "尴尬"}]
        self.service.reply(self.account, {"depth": "basic", "messages": [{"from": "friend", "text": "好尴尬"}],
                                         "stickers": items})
        self.assertEqual(self.finish()["result"], {"messages": [], "stickerKey": "b" * 32})
        self.assertEqual(self.models.requests[-1]["prompt"]["stickers"], [
            {"index": 1, "caption": "庆祝"}, {"index": 2, "caption": "尴尬"}])


    def test_auto_sent_text_is_excluded_from_reply_samples_and_profile_corpus(self):
        row = dialogue()[1]
        self.assertIsNotNone(profile_message(row, self.account, "friend-a"))
        self.assertIsNotNone(reply_sample_message(row, "friend-a"))
        row["autoReply"] = True
        self.assertIsNone(profile_message(row, self.account, "friend-a"))
        self.assertIsNone(reply_sample_message(row, "friend-a"))

    def test_parse_route_cleans_the_router_answer(self):
        route = parse_route('前言 {"depth":"turbo","research":{"events":["a",3],"periods":[],'
                            '"queries":["  最近 ", "最近", 5]}} 后记')
        self.assertEqual(route, {"depth": "standard", "events": ["a"], "periods": [], "queries": ["最近"]})

    def test_a_small_context_window_drops_the_last_examples_first(self):
        self.build()
        self.models.context_tokens = 4500
        self.service.reply(self.account, {"messages": [{"from": "friend", "text": "周末一起吃饭吗"}]})
        self.assertEqual(self.finish()["state"], "done")
        request = self.models.requests[-1]
        self.assertEqual(request["options"]["maxOutputTokens"], 1500, "the output cap fits the window")
        self.assertLessEqual(len(request["system"]) + len(json.dumps(request["prompt"], ensure_ascii=False)),
                             4500 - 1500 - 1000)
        self.models.context_tokens, self.models.replies = 2048, [REPLY]
        self.service.reply(self.account, {"messages": [{"from": "friend", "text": "周末一起吃饭吗"}]})
        self.assertEqual(self.finish()["state"], "done")
        self.assertEqual(self.models.requests[-1]["options"]["maxOutputTokens"], 8192)

    def test_preconditions_fail_fast_without_starting_a_task(self):
        friend = {"messages": [{"from": "friend", "text": "在吗"}]}
        with self.assertRaises(SelfError) as caught:
            self.service.reply(self.account, friend)
        self.assertEqual(caught.exception.code, "no-samples")
        self.build()
        self.models.configured = False
        with self.assertRaises(SelfError) as caught:
            self.service.reply(self.account, friend)
        self.assertEqual(caught.exception.message, "尚未配置回复模型，请先在模型设置中配置")
        for bad in ({}, {"messages": []}, {"messages": [{"from": "me", "text": "我先说"}]},
                    {"messages": [{"from": "friend", "text": "  "}]},
                    {"messages": [{"from": "stranger", "text": "嗨"}]},
                    {"messages": [{"from": "friend", "text": "长" * (TURN_CHARS + 1)}]},
                    {"messages": [{"from": "friend", "text": "嗨"}] * (MAX_TURNS + 1)}):
            with self.assertRaises(SelfError) as caught:
                self.service.reply(self.account, bad)
            self.assertEqual(caught.exception.code, "invalid-request", bad)
        self.assertEqual(self.plugin.tasks, [])
        self.assertEqual(self.service.reply_status(self.account), {"state": "idle"})

    def test_a_gateway_blip_before_start_is_retried_and_a_lasting_one_is_named(self):
        self.build()
        friend = {"messages": [{"from": "friend", "text": "周末一起吃饭吗"}]}
        ready, logs = self.models.service, []
        self.plugin.log = lambda message, level="info": logs.append((level, message))
        failures = [CoreError(503, "upstream-unavailable", "统一模型网关暂时不可用或正在切换模型")]

        def flaky(refresh=False):
            if failures:
                raise failures.pop()
            return ready(refresh)
        self.models.service = flaky
        with mock.patch("self_model.time.sleep") as sleep:
            self.service.reply(self.account, friend)
            self.assertEqual(self.finish()["state"], "done")
            sleep.assert_called_once()
            self.models.service = lambda refresh=False: (_ for _ in ()).throw(
                CoreError(503, "upstream-unavailable", "统一模型网关暂时不可用或正在切换模型"))
            with self.assertRaises(SelfError) as caught:
                self.service.reply(self.account, friend)
        self.assertEqual(caught.exception.code, "upstream-unavailable")
        self.assertEqual(caught.exception.message, "模型服务连接失败或繁忙，请稍后重试")
        self.assertEqual(logs, [("error", "model service check failed: upstream-unavailable")])
        self.assertEqual(len(self.plugin.tasks), 1, "the lasting failure starts no task")

    def test_failures_are_short_and_a_running_reply_is_reused_then_cancelled_on_close(self):
        self.build()
        friend = {"messages": [{"from": "friend", "text": "周末一起吃饭吗"}]}
        self.models.replies = [ModelError("auth", "provider said PRIVATE", http_status=401)]
        self.service.reply(self.account, friend)
        status = self.finish()
        self.assertEqual((status["state"], status["error"]), ("error", "模型服务认证失败，请检查模型设置"))
        self.assertNotIn("PRIVATE", json.dumps(status, ensure_ascii=False))
        self.models.replies, self.models.gate = [REPLY], threading.Event()
        first = self.service.reply(self.account, friend)
        second = self.service.reply(self.account, {"messages": [{"from": "friend", "text": "换个问题"}]})
        self.assertEqual(first["id"], second["id"])
        self.service.close()
        self.models.gate.set()
        status = self.finish()
        self.assertEqual(status["state"], "cancelled")
        self.assertNotIn("result", status)

    def test_eval_guards_default_to_unchanged_retrieval_and_pass_through(self):
        self.build()
        turns = [{"from": "friend", "text": "周末一起吃饭吗"}]
        with mock.patch.object(Retrieval, "search", autospec=True, side_effect=Retrieval.search) as search:
            self.service.reply(self.account, {"messages": turns})
            self.assertEqual(self.finish()["state"], "done")
        self.assertTrue(search.call_args_list)
        for call in search.call_args_list:
            self.assertNotIn("beforeTimeMs", call.args[1])
            self.assertNotIn("excludeMessageIds", call.args[1])
        status = self.service.reply_status(self.account)
        self.assertTrue(status["sources"])
        for bad in ({"beforeTimeMs": "x"}, {"beforeTimeMs": 0}, {"excludeSampleIds": "m2"},
                    {"excludeMessageIds": [1]}, {"excludeSampleIds": ["a"] * 501}):
            with self.assertRaises(SelfError) as caught:
                self.service.reply(self.account, {"messages": turns, **bad})
            self.assertEqual(caught.exception.code, "invalid-request")

    def test_eval_before_time_hides_samples_from_on_or_after_the_reply(self):
        self.build()
        turns = [{"from": "friend", "text": "周末一起吃饭吗"}]
        with mock.patch.object(Retrieval, "search", autospec=True, side_effect=Retrieval.search) as search:
            self.service.reply(self.account, {"messages": turns, "beforeTimeMs": BASE + 3000})
            self.assertEqual(self.finish()["state"], "done")
        self.assertTrue(search.call_args_list)
        for call in search.call_args_list:
            self.assertEqual(call.args[1].get("beforeTimeMs"), BASE + 3000)
        status = self.service.reply_status(self.account)
        self.assertTrue(status["sources"], "the earliest exchange stays visible")
        self.assertTrue(all(row["reply"].endswith("0") for row in status["sources"]), status["sources"])

    def test_eval_exclude_sample_ids_drops_that_sample_from_the_examples(self):
        self.build()
        turns = [{"from": "friend", "text": "周末一起吃饭吗"}]
        self.service.reply(self.account, {"messages": turns})
        self.assertEqual(self.finish()["state"], "done")
        top = self.service.reply_status(self.account)["sources"][0]["id"]
        self.models.replies = [REPLY]
        with mock.patch.object(Retrieval, "search", autospec=True, side_effect=Retrieval.search) as search:
            self.service.reply(self.account, {"messages": turns, "excludeSampleIds": [top],
                                              "excludeMessageIds": ["m2", "m1"]})
            self.assertEqual(self.finish()["state"], "done")
        for call in search.call_args_list:
            self.assertEqual(call.args[1].get("excludeMessageIds"), ["m1", "m2"], "ids are passed through sorted")
        self.assertNotIn(top, {row["id"] for row in self.service.reply_status(self.account)["sources"]})

    def test_query_parse_and_conversation_bounds(self):
        turns = conversation({"messages": [{"from": "friend", "text": " 在吗 "}, {"from": "me", "text": "在"},
                                           {"from": "friend", "text": "吃饭吗"}]})
        self.assertEqual(turns[0]["text"], "在吗")
        self.assertEqual(query(turns), "对方：在吗\n本人：在\n对方：吃饭吗")
        self.assertEqual(focus(turns), turns[2:])
        self.assertEqual(focus(turns[:1] + turns[2:]), [turns[0], turns[2]], "consecutive friend messages stay together")
        self.assertEqual(parse('前言 {"messages":["好呀"," ",3,"走起"]} 后记'), ["好呀", "走起"])
        self.assertEqual(parse('{"messages":"好"}'), ["好"])
        long = parse(json.dumps({"messages": ["长" * (MESSAGE_CHARS + 9)] * (MAX_MESSAGES + 2)}))
        self.assertEqual((len(long), len(long[0])), (MAX_MESSAGES, MESSAGE_CHARS))
        for raw in ("", "[]", '{"messages":[]}', '{"reply":"好"}'):
            with self.assertRaises(SelfError):
                parse(raw)

    @staticmethod
    def _history(pattern, start=BASE, step=10_000_000):
        """One friend message then ``count`` of mine per round, rounds ``step`` ms apart, seq with gaps."""
        rows, seq = [], 0
        for number, count in enumerate(pattern):
            when = start + number * step
            seq += 3
            rows.append({"seq": seq, "side": "other", "time": when})
            for offset in range(count):
                seq += 1
                rows.append({"seq": seq, "side": "self", "time": when + 1000 * (offset + 1)})
        return rows

    class HistoryCore:
        def __init__(self, rows):
            self.rows, self.reads = rows, []

        def history_status(self, account, user):
            return {"watermark": {"seq": self.rows[-1]["seq"]} if self.rows else None}

        def history_messages(self, account, user, after=None, limit=500):
            self.reads.append((after, limit))
            rows = [row for row in self.rows if row["seq"] > (after or 0)]
            return {"messages": [dict(row) for row in rows[:limit]], "next": rows[limit - 1]["seq"] if len(rows) > limit else None}

    def test_count_habit_comes_from_this_friend_then_the_samples_then_the_default(self):
        self.count.stop()
        core = self.HistoryCore(self._history([1, 1, 1, 2, 2, 3]))
        habit = count_habit(core, self.account, "friend-a", None, [{"reply": "好"}])
        self.assertEqual(habit, {"typical": 2, "source": "friend",
                                 "line": "本人回这位好友时一次发：1 条 50%、2 条 33%、3 条及以上 17%（6 轮）"})
        samples = [{"reply": "好"}, {"reply": "好"}, {"reply": "好"}, {"reply": "一\n二\n三"}]
        thin = self.HistoryCore(self._history([3, 3, 3, 3]))
        self.assertEqual(count_habit(thin, self.account, "friend-a", None, samples),
                         {"typical": 1, "source": "samples", "line": "本人在相近情境的 4 次历史回复里一次发：1 条 75%、3 条及以上 25%"})
        self.assertEqual(count_habit(core, self.account, None, None, samples)["source"], "samples", "no friend, no habit read")
        self.assertEqual(count_habit(thin, self.account, "friend-a", None, []), {"typical": 2, "source": "default", "line": None})
        broken = mock.Mock(history_status=mock.Mock(side_effect=CoreError(503, "data-busy", "忙")))
        self.assertEqual(friend_counts(broken, self.account, "friend-a"), [])

    def test_count_habit_only_reads_messages_before_the_evaluation_cut(self):
        rows = self._history([1] * 6 + [4] * 6)
        core = self.HistoryCore(rows)
        cut = rows[[row["side"] for row in rows].index("other", 12)]["time"]
        self.assertEqual(friend_counts(core, self.account, "friend-a", cut), [1] * 6)
        self.assertEqual(friend_counts(core, self.account, "friend-a", cut + 2500), [1] * 6 + [2], "a run cut mid-way")
        self.assertEqual(friend_counts(core, self.account, "friend-a"), [1] * 6 + [4] * 6)
        long = self.HistoryCore(self._history([1] * 900))
        friend_counts(long, self.account, "friend-a", BASE + 500 * 10_000_000)
        self.assertLessEqual(len(long.reads), 20 + self_trial.HABIT_ROWS // self_trial.HABIT_PAGE + 2)

    def test_trial_points_are_lenient_and_answered_reply_points_raise_the_cap(self):
        self.build()
        self.count.return_value = {"typical": 1, "source": "friend", "line": "本人回这位好友时一次发：1 条 100%（9 轮）"}
        turns = [{"from": "me", "text": "在吗"}, {"from": "friend", "text": "在"},
                 {"from": "friend", "text": "周六几点见"}, {"from": "friend", "text": "那部电影你看了没"}]
        answer = {"points": [{"turn": 2, "action": "skip"}, {"turn": 3, "action": "reply"}, {"turn": 4, "action": "reply"}],
                  "messages": [{"text": "三点", "answers": [3]}, {"text": "还没看", "answers": [4]}, {"text": "你呢", "answers": []}]}
        self.models.replies = [json.dumps(answer, ensure_ascii=False)]
        self.service.reply(self.account, {"messages": turns, "depth": "basic"})
        status = self.finish()
        self.assertEqual(status["result"], {"messages": ["三点", "还没看 你呢"]})
        self.assertEqual((status["count"], status["countSource"], status["countCap"]), (1, "friend", 2))
        request = self.models.requests[-1]
        self.assertEqual(request["prompt"]["count"], 1)
        self.assertEqual(request["prompt"]["countHabit"], "本人回这位好友时一次发：1 条 100%（9 轮）")
        self.assertEqual([turn.get("turn") for turn in request["prompt"]["conversation"]], [None, 2, 3, 4])
        self.assertEqual([turn.get("round") for turn in request["prompt"]["conversation"]], [None, True, True, True])
        self.assertIn(ROUND_RULES, request["system"])
        self.assertIn("不要为凑条数添内容", request["system"])
        self.assertIn('"messages":[{"text":"第一条回复","answers":[2]},{"text":"第二条回复","answers":[3,4]}]}', request["system"])
        self.assertNotIn("sendAsVoice", request["system"])
        for reply in ({**answer, "messages": [{"text": "三点", "answers": [3]}]}, {"messages": ["三点", "电影还没看"]}):
            calls = len(self.models.requests)
            self.models.replies = [json.dumps(reply, ensure_ascii=False)]
            self.service.reply(self.account, {"messages": turns, "depth": "basic"})
            status = self.finish()
            self.assertEqual(status["state"], "done", status)
            self.assertEqual(len(self.models.requests), calls + 1)
            self.assertEqual(len(status["result"]["messages"]), 1)
            self.assertTrue(status["pointNotes"])

    def test_trial_user_only_sets_whose_count_habit_applies(self):
        self.build()
        turns = [{"from": "friend", "text": "周末一起吃饭吗"}]
        with mock.patch.object(Retrieval, "search", autospec=True, side_effect=Retrieval.search) as search:
            self.service.reply(self.account, {"messages": turns, "user": "friend-a", "beforeTimeMs": BASE + 99_000})
            self.assertEqual(self.finish()["state"], "done")
        self.assertEqual(self.count.call_args.args[2:4], ("friend-a", BASE + 99_000))
        self.assertTrue(all(call.args[2] is None and "onlyUser" not in call.args[1] for call in search.call_args_list),
                        "retrieval stays that of a trial without a friend")
        self.assertNotIn("contactMemories", self.models.requests[-1]["prompt"])
        self.service.reply(self.account, {"messages": turns})
        self.finish()
        self.assertIsNone(self.count.call_args.args[2])
        for bad in ("room@chatroom", "", 3, "a/b"):
            with self.assertRaises(SelfError):
                self.service.reply(self.account, {"messages": turns, "user": bad})


    def test_shared_count_rule_is_deterministic(self):
        from kyf_plugin import reply_counts
        self.assertEqual(reply_counts.typical([1] * 6 + [2] * 3 + [3]), 2)
        self.assertEqual(reply_counts.typical([1] * 8 + [4] * 2), 1)
        self.assertEqual(reply_counts.typical([]), 2, "the default (1, 1, 2)")
        self.assertEqual(reply_counts.cap(1, 3), 3)
        self.assertEqual(reply_counts.cap(2, 0), 2)
        self.assertEqual(reply_counts.cap(1, 9), MAX_MESSAGES)
        rows = [{"side": "other", "time_ms": 1}, {"side": "self", "time_ms": 2}, {"side": "self", "time_ms": 3},
                {"side": "system", "time_ms": 4}, {"side": "self", "time_ms": 5},
                {"side": "other", "time_ms": 6}, {"side": "self", "time_ms": 6 + reply_counts.GAP_MS + 1}]
        self.assertEqual(reply_counts.reply_counts(rows), [2])


    def test_fit_plan_merges_without_losing_text(self):
        quote = "a" * 64
        items = [{"text": "一", "sendAsVoice": False}, {"text": "二", "sendAsVoice": False, "quoteMessageId": quote},
                 {"text": "三", "sendAsVoice": True}]
        self.assertEqual(fit_plan(items, 2), [items[0], {"text": "二 三", "sendAsVoice": False, "quoteMessageId": quote}])
        self.assertEqual(fit_plan(items, 3), items)
        self.assertEqual(fit_plan(items, None), items)
        self.assertEqual(fit_plan([{"text": "一", "sendAsVoice": True}, {"text": "二", "sendAsVoice": True}], 1),
                         [{"text": "一 二", "sendAsVoice": True}])
        self.assertEqual(fit_plan(["坏", "坏"], 1), ["坏", "坏"], "malformed plans are left for reply_plan")

    def test_fit_merges_surplus_and_keeps_shorter_replies(self):
        self.assertEqual(fit(["一", "二", "三"], 2), ["一", "二 三"])
        self.assertEqual(fit(["一", "二", "三"], 1), ["一 二 三"])
        self.assertEqual(fit(["一"], 3), ["一"])
        self.assertEqual(len(fit(["长" * MESSAGE_CHARS, "短"], 1)[0]), MESSAGE_CHARS)


    EVAL_SETTINGS = {"analysisDepth": "deep", "replyDepth": "basic", "analysisGrain": "6"}
    MEMORY = {"id": "drink", "text": "喝茶选无糖", "tags": ["偏好与忌口"], "status": "confirmed"}
    PLAN = json.dumps({"queries": []})
    SENDABLE = '{"messages":[{"text":"好呀","sendAsVoice":false}]}'

    def _simulated(self, params, user="friend-a"):
        started = self.service.simulate(self.account, user, params)
        self.finish()
        return self.service.simulate_status(self.account, user, {"id": started["id"]}), started["id"]

    def test_simulate_without_evaluation_parameters_keeps_the_request_unchanged(self):
        """缺省参数时请求逐字节不变：系统提示、prompt 字段、step 名、产物形状、关系记忆照读。"""
        self.build()
        self.models.replies = [self.PLAN, REPLY]
        turns = [{"from": "me", "text": "在的"}, {"from": "friend", "text": "周末一起吃饭吗"}]
        with mock.patch.object(self.core, "confirmed_memories", return_value=[self.MEMORY]) as read:
            status, identifier = self._simulated({"messages": turns})
        self.assertEqual(status["state"], "done", status)
        self.assertEqual(status["result"], {"messages": ["好呀", "周六中午行不"], "timeline": []})
        request = self.models.requests[-1]
        self.assertEqual(request["step"], "self-trial", "a non-sendable research reply keeps the trial step")
        self.assertEqual(request["system"], PRIVATE_DIALOGUE + "\n" + "\n".join([
            self_trial.ROLE, self_trial.INPUT, self_trial.ANSWER, self_trial.STYLE + self_trial.COUNT_RULE,
            self_trial.SELF_QUESTIONS, self_trial.REAL_ME, self_trial.EXAMPLES,
            self_trial.DATA + self_trial.OWN_VOICE, self_trial.TRIAL_FORMAT]))
        prompt = request["prompt"]
        self.assertEqual(set(prompt), {"profile", "facts", "tags", "conversation", "count", "contactMemories",
                                       "examples"})
        self.assertEqual(prompt["conversation"], [{"from": "me", "text": "在的"},
                                                  {"from": "friend", "text": "周末一起吃饭吗", "round": True}])
        self.assertEqual(prompt["contactMemories"], [{"text": self.MEMORY["text"]}])
        read.assert_called_once_with(self.account, "friend-a")
        self.assertIn(identifier, self.service.simulations)
        self.assertEqual(self.service.eval_simulations, {})
        self.assertFalse(hasattr(self.service, "auto_reply"))
        for key in ("recallCount", "usedCount", "semanticPartial", "semanticScanned", "pointRetries"):
            self.assertNotIn(key, status)
        self.assertNotIn("target", prompt["conversation"][-1])
        self.assertEqual((request["jsonMode"], request["options"]["maxOutputTokens"]), (True, 8192))
        self.assertNotIn("thinking", request["options"], "the reply keeps the model's own reasoning")


    def test_any_evaluation_parameter_leaves_contact_memories_out(self):
        """只要带任一评测参数：confirmed_memories 不被调用，prompt 里没有非空 contactMemories。"""
        self.build()
        turns = [{"from": "friend", "text": "周末一起吃饭吗"}]
        with mock.patch.object(self.core, "confirmed_memories", return_value=[self.MEMORY]) as read:
            for extra in ({"beforeTimeMs": BASE + 10_000}, {"excludeSampleIds": ["ghost"]},
                          {"excludeMessageIds": ["m1"]}, {"asAutoReply": True}):
                with self.subTest(extra=extra):
                    self.models.replies = [self.SENDABLE if "asAutoReply" in extra else REPLY]
                    status, _ = self._simulated({"messages": turns, "depth": "basic", **extra})
                    self.assertEqual(status["state"], "done", status)
                    self.assertNotIn("contactMemories", self.models.requests[-1]["prompt"])
        read.assert_not_called()
        for bad in ({"asAutoReply": "yes"}, {"beforeTimeMs": 0}, {"excludeSampleIds": "m2"},
                    {"excludeMessageIds": [1]}):
            with self.subTest(bad=bad), self.assertRaises(SelfError) as caught:
                self.service.simulate(self.account, "friend-a", {"messages": turns, **bad})
            self.assertEqual(caught.exception.code, "invalid-request")

    def test_evaluation_jobs_live_in_their_own_table_with_their_own_limit(self):
        self.build()
        self.core.plugin_settings = dict(self.EVAL_SETTINGS)
        gate = threading.Event()
        self.models.gate = gate
        self.models.replies = [self.SENDABLE] * 8
        turns = [{"from": "friend", "text": "周末一起吃饭吗"}]
        evaluation = {"messages": turns, "asAutoReply": True}
        first = self.service.simulate(self.account, "friend-a", evaluation)
        second = self.service.simulate(self.account, "friend-a", evaluation)
        with self.assertRaises(SelfError) as caught:
            self.service.simulate(self.account, "friend-a", evaluation)
        self.assertEqual(caught.exception.code, "service-busy", "评测并发上限是 2")
        production = self.service.simulate(self.account, "friend-a", {"messages": turns, "depth": "basic"})
        self.assertEqual({first["id"], second["id"]}, set(self.service.eval_simulations))
        self.assertEqual(set(self.service.simulations), {production["id"]})
        self.assertEqual(self.service.simulate_status(self.account, "friend-a", {"id": first["id"]})["id"], first["id"])
        self.assertEqual(self.service.simulate_status(self.account, "friend-a",
                                                      {"id": production["id"]})["id"], production["id"])
        with self.assertRaises(SelfError):
            self.service.simulate_status(self.account, "friend-b", {"id": first["id"]})
        gate.set()
        self.finish()
        self.assertEqual(self.service.simulate_status(self.account, "friend-a", {"id": first["id"]})["state"], "done")

    def test_evaluation_guards_reach_retrieval_through_simulate(self):
        self.build()
        turns = [{"from": "friend", "text": "周末一起吃饭吗"}]
        with mock.patch.object(Retrieval, "search", autospec=True, side_effect=Retrieval.search) as search:
            self.models.replies = [self.PLAN, REPLY]
            status, _ = self._simulated({"messages": turns, "beforeTimeMs": BASE + 3000})
        self.assertEqual(status["state"], "done", status)
        self.assertTrue(search.call_args_list)
        for call in search.call_args_list:
            self.assertEqual(call.args[1].get("beforeTimeMs"), BASE + 3000)
        self.assertTrue(status["sources"])
        self.assertTrue(all(row["reply"].endswith("0") for row in status["sources"]), status["sources"])
        with mock.patch.object(Retrieval, "search", autospec=True, side_effect=Retrieval.search) as search:
            self.models.replies = [self.PLAN, REPLY]
            self._simulated({"messages": turns})
        for call in search.call_args_list:
            self.assertNotIn("beforeTimeMs", call.args[1])
            self.assertNotIn("excludeMessageIds", call.args[1])
        top = status["sources"][0]["id"]
        self.models.replies = [self.PLAN, REPLY]
        excluded, _ = self._simulated({"messages": turns, "excludeSampleIds": [top]})
        self.assertNotIn(top, {row["id"] for row in excluded["sources"]})

    def test_as_auto_reply_can_skip_and_reports_its_diagnostics(self):
        self.build()
        self.core.plugin_settings = dict(self.EVAL_SETTINGS)
        self.models.replies = ['{"skip":true,"reason":"对方说晚安了"}']
        status, _ = self._simulated({"messages": [{"from": "friend", "text": "晚安"}], "asAutoReply": True})
        self.assertEqual(status["state"], "done", status)
        self.assertEqual(status["result"], {"skip": True, "reason": "对方说晚安了"})
        self.assertNotIn("timeline", status["result"])
        for key in ("mode", "recallCount", "usedCount", "semanticPartial", "semanticScanned", "pointRetries"):
            self.assertIn(key, status)
        self.assertGreaterEqual(status["recallCount"], status["usedCount"])
        self.assertEqual(status["usedCount"], len(status["sources"]))
        self.assertEqual(status["pointRetries"], 0)

    def test_eval_exclude_message_ids_drops_that_friend_sample_from_simulate(self):
        """excludeMessageIds 在 simulate 路径上真的生效（search 只对同联系人应用它）。"""
        self.build()
        turns = [{"from": "friend", "text": "周末一起吃饭吗"}]
        self.models.replies = [self.PLAN, REPLY]
        baseline, _ = self._simulated({"messages": turns})
        self.assertTrue(baseline["sources"])
        store, _ = self.service.accounts[self.account]
        own = [row for row in baseline["sources"] if row["user"] == "friend-a"]
        self.assertTrue(own, "this friend's own samples are retrieved")
        evidence = json.loads(store.rows("SELECT evidence FROM samples WHERE id=?", (own[0]["id"],))[0]["evidence"])
        excluded_ids = [item["id"] for item in evidence]
        self.models.replies = [self.PLAN, REPLY]
        status, _ = self._simulated({"messages": turns, "excludeMessageIds": excluded_ids})
        self.assertEqual(status["state"], "done", status)
        self.assertNotIn(own[0]["id"], {row["id"] for row in status["sources"]})
        self.assertTrue(any(row["user"] != "friend-a" for row in status["sources"]))

    def test_production_and_evaluation_tables_evict_independently(self):
        self.build()
        self.core.plugin_settings = dict(self.EVAL_SETTINGS)
        self.models.replies = [self.SENDABLE] * 80
        turns = [{"from": "friend", "text": "周末一起吃饭吗"}]
        evaluation = {"messages": turns, "asAutoReply": True}
        production = {"messages": turns, "depth": "basic"}
        _, first_eval = self._simulated(evaluation)
        _, first_production = self._simulated(production)
        for _ in range(self.service.KEEP_SIMULATIONS + 3):
            self._simulated(production)
        self.assertNotIn(first_production, self.service.simulations)
        self.assertLessEqual(len(self.service.simulations), self.service.KEEP_SIMULATIONS + 1)
        self.assertIn(first_eval, self.service.eval_simulations, "production churn never evicts an evaluation job")
        self.assertEqual(len(self.service.eval_simulations), 1)
        for _ in range(self.service.KEEP_EVAL_SIMULATIONS + 3):
            self._simulated(evaluation)
        self.assertNotIn(first_eval, self.service.eval_simulations)
        self.assertLessEqual(len(self.service.eval_simulations), self.service.KEEP_EVAL_SIMULATIONS + 1)
        self.assertLessEqual(len(self.service.simulations), self.service.KEEP_SIMULATIONS + 1)


    def test_as_auto_reply_depth_falls_back_to_the_plugin_setting(self):
        self.build()
        self.core.plugin_settings = dict(self.EVAL_SETTINGS)
        turns = [{"from": "friend", "text": "周末一起吃饭吗"}]
        self.models.replies = [self.SENDABLE]
        status, _ = self._simulated({"messages": turns, "asAutoReply": True})
        self.assertEqual((status["depth"], self.models.requests[-1]["options"]["maxOutputTokens"]), ("basic", 1024))
        self.models.replies = [self.PLAN, self.SENDABLE]
        status, _ = self._simulated({"messages": turns, "asAutoReply": True, "depth": "deep"})
        self.assertEqual((status["depth"], self.models.requests[-1]["options"]["maxOutputTokens"]), ("deep", 8192))
        self.models.replies = [self.PLAN, REPLY]
        status, _ = self._simulated({"messages": turns})
        self.assertEqual(status["depth"], "deep")

    def test_point_notes_do_not_cause_retries_but_protocol_errors_still_do(self):
        self.build()
        self.core.plugin_settings = dict(self.EVAL_SETTINGS)
        round_turns = [{"from": "me", "text": "在吗"}, {"from": "friend", "text": "在", "round": True},
                       {"from": "friend", "text": "周六几点见", "round": True}]

        def points(messages):
            return json.dumps({"points": [{"turn": 2, "action": "reply"}, {"turn": 3, "action": "reply"}],
                               "messages": messages}, ensure_ascii=False)

        self.models.replies = [points([{"text": "三点", "sendAsVoice": False, "answers": [2]}])]
        status, _ = self._simulated({"messages": round_turns, "asAutoReply": True})
        self.assertEqual(status["state"], "done", status)
        self.assertEqual(status["result"], {"messages": [{"text": "三点", "sendAsVoice": False}]})
        self.assertEqual(status["pointNotes"], ["reply-missed"])
        self.assertEqual(status["pointRetries"], 0)
        self.assertNotIn("上一次输出没有通过检查", self.models.requests[-1]["system"])
        self.models.replies = ['{"messages":[{"text":"好呀","sendAsVoice":true}]}',
                               ModelError("empty-response", "上游流中断"), self.SENDABLE]
        status, _ = self._simulated({"messages": round_turns, "asAutoReply": True})
        self.assertEqual(status["state"], "done", status)
        self.assertEqual(status["pointRetries"], 0)
        self.assertEqual(len(self.models.requests[-3:]), 3)


if __name__ == "__main__":
    unittest.main()
