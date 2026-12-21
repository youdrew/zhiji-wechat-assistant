"""Local analysis and conversation utilities.

Copyright 2026 Know Your Friends contributors. SPDX-License-Identifier: Apache-2.0"""
import http.server
import io
import json
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "plugin-sdk/python"), str(ROOT / "plugins"), str(ROOT / "plugins/kyf.self-analysis/backend"),
                str(ROOT / "plugins/kyf.self-analysis/tests")]
import self_agent_reply
import self_dsh
from self_agent_reply import AgentAutoReply, CoreHistory, habit_from_rows, recency, timed_turns
from self_contracts import SelfError
from self_dsh import EngineError, ModelRelay, launch_patch
from self_reply_agent import (ReplyTools, ToolServer, checked_output, first_prompt, json_payload, relative, rule_checks,
                              to_plan)
from self_service import Service
from self_trial import AutoReply
from test_draft import Models, Plugin
from test_self_analysis import Core, dialogue

DAY = 86_400_000
NOW = 1_796_000_000_000


def output(**changes):
    value = {"understanding": {"friendIntent": "邀约", "openQuestions": [], "friendGuesses": [], "plans": [],
                               "whoOwes": "", "selfSaid": [], "mood": "轻松"},
             "decision": "reply", "reason": "", "points": [{"answers": "q1", "stance": "好", "source": "conversation"}],
             "messages": ["好啊"]}
    value.update(changes)
    return value


class FakeHistory:
    def __init__(self, rows):
        self.rows = rows

    def messages(self, user, until_ms, limit, terms=(), since_ms=None):
        rows = [row for row in self.rows if row["time"] < until_ms and (since_ms is None or row["time"] >= since_ms)]
        if terms:
            rows = [row for row in rows if any(term in row["text"] for term in terms)]
        return rows[-limit:]

    def my_messages(self, since_ms, until_ms, terms, limit):
        return [{"time": row["time"], "chat": "私聊·甲", "text": row["text"]} for row in self.rows
                if row["from"] == "me" and since_ms <= row["time"] < until_ms and any(term in row["text"] for term in terms)][-limit:]

    def habit(self, user, before_ms):
        return {"typicalCount": 1, "p90Count": 2, "medianChars": 6, "p90Chars": 12}

    def relationship(self, user, before_ms):
        return {"messagesTotal": len(self.rows)}


class OutputTests(unittest.TestCase):
    def test_relative_times_read_like_a_chat(self):
        self.assertTrue(relative(NOW - 3 * 60_000, NOW).startswith("3 分钟前"))
        self.assertTrue(relative(NOW - 10, NOW).startswith("刚刚"))
        self.assertIn("月", relative(NOW - 9 * DAY, NOW))

    def test_payload_tolerates_a_fence_and_lead_in_but_needs_an_object(self):
        self.assertEqual(json_payload("好的：\n```json\n{\"a\":1}\n```")["a"], 1)
        with self.assertRaises(ValueError):
            json_payload("没有 JSON")
        narrated = '先查一下 {"query": "x"} 然后回答：{"decision":"reply","messages":["好"],"understanding":{}}'
        self.assertEqual(json_payload(narrated)["messages"], ["好"])

    def test_bracket_slips_in_the_answer_are_repaired(self):
        extra = ('{"understanding":{"friendGuesses":["甲","乙"]],"plans":[]},"needsOwner":false,"decision":"reply",'
                 '"points":[{"answers":"问哪件","source":"conversation"}],"messages":["你说哪件？"]}')
        self.assertEqual(checked_output(json_payload(extra))["messages"], ["你说哪件？"])
        quote = '{"understanding":{"mood":"随意"}"\n"decision":"reply","messages":["好 [呲牙]"]}'
        value = json_payload(quote)
        self.assertEqual((value["decision"], value["understanding"]), ("reply", {"mood": "随意"}))
        brackets_in_text = '{"understanding":{"x":["a]"]]},"decision":"reply","messages":["[捂脸] }"]}'
        self.assertEqual(json_payload(brackets_in_text)["messages"], ["[捂脸] }"])

    def test_an_answer_beyond_repair_reports_where_the_syntax_breaks(self):
        broken = '{"understanding":{"a":"b"},"decision":"reply","messages":["好"],"points":[{"answers":"x" "y"}]}'
        with self.assertRaises(ValueError) as caught:
            json_payload(broken)
        self.assertIn("JSON 语法错误", str(caught.exception))
        self.assertNotIn("decision", str(caught.exception))
        self.assertLessEqual(len(str(caught.exception)), 80)

    def test_a_skip_without_decision_still_counts_as_the_answer(self):
        self.assertEqual(checked_output(json_payload('先想想 {"q":1} {"skip":true,"reason":"要本人定"}'))["decision"], "skip")

    def test_a_line_break_becomes_its_own_bubble(self):
        checked = checked_output({"decision": "reply", "messages": [
            {"text": "有空的！火锅好呀～\n周六还是周天？\r\n\n我晚上都行", "quoteTurn": 1}, "我请你\t吧"]})
        self.assertEqual(checked["messages"], ["有空的！火锅好呀～", "周六还是周天？", "我晚上都行", "我请你 吧"])
        self.assertEqual(checked["quotes"], [1, None, None, None])
        plan = to_plan(checked, quote_targets={1: "a" * 64})
        from kyf_plugin.reply_plan import reply_plan
        self.assertEqual(len(reply_plan(plan)["messages"]), 4)

    def test_output_is_checked_and_capped(self):
        checked = checked_output(output(messages=[str(index) for index in range(9)], points=[{"source": "guess"}]))
        self.assertEqual(len(checked["messages"]), 6)
        self.assertEqual(checked["messages"][-1], "5678")
        self.assertEqual(checked["points"][0]["source"], "unknown")
        self.assertEqual(checked_output(output(decision="maybe"))["decision"], "reply")
        with self.assertRaises(ValueError):
            checked_output(output(decision="maybe", messages=[]))
        with self.assertRaises(ValueError):
            checked_output(output(messages=[]))
        skipped = checked_output(output(decision="skip", reason="要本人决定", messages=["不发"]))
        self.assertEqual(skipped["messages"], [])
        self.assertEqual(to_plan(skipped), {"skip": True, "reason": "要本人决定"})
        self.assertEqual(to_plan(checked_output(output()))["messages"], [{"text": "好啊", "sendAsVoice": False}])

    def test_rule_checks_catch_day_payer_and_length_but_pass_a_matching_reply(self):
        today = "2026-11-30"
        habit = {"p90Count": 2, "p90Chars": 10}
        plans = {"plans": [{"who": "本人", "what": "请喝咖啡", "when": today}], "whoOwes": "本人请对方喝咖啡"}
        ok = checked_output(output(understanding={**output()["understanding"], **plans}, messages=["今天我请你"]))
        self.assertEqual(rule_checks(ok, NOW, habit), [])
        wrong_day = checked_output(output(understanding={**output()["understanding"], **plans}, messages=["明天给你安排"]))
        self.assertTrue(any("明天" in reason for reason in rule_checks(wrong_day, NOW, habit)))
        wrong_payer = checked_output(output(understanding={**output()["understanding"], **plans}, messages=["那你请我"]))
        self.assertTrue(any("本人请客" in reason for reason in rule_checks(wrong_payer, NOW, habit)))
        long = checked_output(output(messages=["一" * 40, "二", "三", "四"]))
        reasons = rule_checks(long, NOW, habit)
        self.assertEqual(len(reasons), 2)
        self.assertEqual(rule_checks(checked_output(output(decision="skip", messages=[])), NOW, habit), [])

    def test_first_prompt_carries_times_round_and_ai_marks(self):
        turns = [{"from": "me", "text": "在", "time": NOW - DAY, "autoReply": True},
                 {"from": "friend", "text": "吃饭吗", "time": NOW - 60_000, "round": True}]
        prompt = first_prompt(turns, NOW, "甲", {"myReplyHabit": "1 条"}, "暂无数据")
        payload = json.loads(prompt[prompt.index("{"):])
        self.assertEqual(payload["conversation"][0]["autoReply"], True)
        self.assertTrue(payload["conversation"][0]["when"].startswith("昨天"))
        self.assertTrue(payload["conversation"][1]["round"])
        self.assertEqual(payload["myState"], "暂无数据")


class ToolTests(unittest.TestCase):
    def setUp(self):
        rows = [{"time": NOW - 40 * DAY, "from": "friend", "text": "上次那家火锅店叫啥"},
                {"time": NOW - 39 * DAY, "from": "me", "text": "海底捞吧"},
                {"time": NOW - 2 * DAY, "from": "me", "text": "驾照科目二过了"},
                {"time": NOW + DAY, "from": "me", "text": "未来的消息不该被看到 火锅"}]
        self.searched = []

        def search(query, only_user, limit):
            self.searched.append((query, only_user, limit))
            return [{"timeMs": NOW - 5 * DAY, "input": "对方：在吗", "reply": "在"}]
        self.tools = ReplyTools(FakeHistory(rows), search, {"background": "", "style": "短句"}, ["性格：外向"],
                                {"events": [{"id": "e1", "title": "考驾照", "when": "2026-11"}], "periods": []},
                                "friend-a", "甲", NOW, NOW - DAY, keep_results=50)

    def call(self, name, args=None):
        text, error = self.tools.call(name, args or {})
        return (json.loads(text) if not error else text), error

    def test_tools_never_see_past_the_cutoff(self):
        found, _ = self.call("get_conversation", {"query": "火锅"})
        self.assertEqual([row["text"] for row in found["messages"]], ["上次那家火锅店叫啥"])
        recent, _ = self.call("search_my_recent_messages", {"query": "驾照 火锅", "days": 7})
        self.assertEqual([row["text"] for row in recent["messages"]], ["驾照科目二过了"])

    def test_profile_relationship_state_and_replies(self):
        profile, _ = self.call("get_my_profile", {"topic": "驾照"})
        self.assertEqual(profile["timeline"]["events"][0]["title"], "考驾照")
        self.assertEqual(profile["profile"], {"style": "短句"})
        relationship, _ = self.call("get_relationship")
        self.assertEqual(relationship["myReplyHabit"]["p90Chars"], 12)
        state, _ = self.call("get_my_state")
        self.assertIn("暂无数据", state["state"])
        replies, _ = self.call("search_my_replies", {"query": "在吗", "scope": "friend", "limit": 3})
        self.assertEqual(replies["replies"][0]["reply"], "在")
        self.assertEqual(self.searched[-1], ("在吗", "friend", 3))
        self.call("search_my_replies", {"query": "安慰人", "scope": "global", "limit": 3})
        self.assertEqual(self.searched[-1], ("安慰人", "global", 3))
        self.assertTrue(all("result" in entry for entry in self.tools.log if entry.get("ok")))

    def test_recent_messages_without_keywords_list_what_i_said_lately(self):
        self.tools.history.my_recent = lambda since, until: [{"time": NOW - DAY, "chat": "私聊·乙", "text": "最近好忙"}]
        recent, error = self.call("search_my_recent_messages", {"days": 10})
        self.assertFalse(error)
        self.assertEqual(recent["messages"][0]["text"], "最近好忙")

    def test_reply_search_asks_for_no_more_than_retrieval_serves(self):
        from self_contracts import MAX_SOURCES
        from self_reply_agent import TOOLS
        schema = next(tool for tool in TOOLS if tool["name"] == "search_my_replies")["inputSchema"]
        self.assertLessEqual(schema["properties"]["limit"]["maximum"], MAX_SOURCES)
        self.call("search_my_replies", {"query": "在吗", "limit": 12})
        self.assertLessEqual(self.searched[-1][2], MAX_SOURCES)

    def test_a_broken_lookup_answers_instead_of_hanging(self):
        self.tools.history.messages = mock.Mock(side_effect=OSError("node gone"))
        text, error = self.tools.call("get_conversation", {})
        self.assertTrue(error)
        self.assertIn("暂时查不到", text)
        text, error = self.tools.call("no_such_tool", {})
        self.assertTrue(error)
        self.assertEqual(self.tools.log[-1]["ok"], False)

    def test_mcp_server_requires_its_secret_and_serves_the_tools(self):
        server = ToolServer(self.tools).start()
        self.addCleanup(server.close)

        def post(body, secret):
            request = urllib.request.Request(server.url, data=json.dumps(body).encode(), method="POST",
                                             headers={"Content-Type": "application/json", "Authorization": "Bearer " + secret})
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(request, timeout=5) as response:
                return json.loads(response.read() or b"null")
        with self.assertRaises(urllib.error.HTTPError):
            post({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, "wrong")
        listed = post({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, server.secret)
        self.assertEqual({tool["name"] for tool in listed["result"]["tools"]},
                         {"get_conversation", "search_my_replies", "search_my_recent_messages", "get_relationship",
                          "get_my_profile", "get_my_state"})
        called = post({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                       "params": {"name": "get_my_state", "arguments": {}}}, server.secret)
        self.assertIn("暂无数据", called["result"]["content"][0]["text"])


class EngineTests(unittest.TestCase):
    def test_launch_patch_keeps_only_the_reply_tools_and_a_read_only_sandbox(self):
        entries = json.loads(launch_patch("m", "http://127.0.0.1:1/v1", "人设 {{x}}", "C:/w"))
        ids = {entry.get("id"): entry for entry in entries}
        self.assertTrue(ids["tool-bash"]["disabled"])
        self.assertTrue(ids["tool-fs"]["disabled"])
        self.assertEqual(ids["sandbox-policy"]["config"]["mode"], "read-only")
        self.assertNotIn("{{", ids["system-prompt"]["config"]["personaPrefix"])
        self.assertEqual(ids["llm-pi-ai"]["config"]["providers"]["zhiji"]["apiKeyEnv"], self_dsh.SECRET_ENV)

    def test_relay_applies_low_thinking_and_needs_its_secret(self):
        seen = []

        class Response(io.BytesIO):
            status = 200
            headers = {"Content-Type": "text/event-stream"}

        def upstream(path, body):
            seen.append((path, body))
            return Response(b'data: {"choices":[],"usage":{"prompt_tokens":5,"completion_tokens":2}}\n\ndata: [DONE]\n\n')
        relay = ModelRelay(upstream, "low").start()
        self.addCleanup(relay.close)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        def post(secret):
            request = urllib.request.Request(relay.url + "/chat/completions", data=json.dumps({"model": "m", "reasoning_effort": "high"}).encode(),
                                             method="POST", headers={"Authorization": "Bearer " + secret, "Content-Type": "application/json"})
            with opener.open(request, timeout=5) as response:
                return response.read()
        with self.assertRaises(urllib.error.HTTPError):
            post("wrong")
        self.assertIn(b"[DONE]", post(relay.secret))
        path, body = seen[-1]
        self.assertEqual(path, "/chat/completions")
        self.assertEqual(body["chat_template_kwargs"]["enable_thinking"], False)
        self.assertNotIn("reasoning_effort", body)
        deadline = time.monotonic() + 5
        while not relay.calls and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertEqual(relay.calls[-1]["inputTokens"], 5)
        with self.assertRaises(ValueError):
            ModelRelay(upstream, "max")


class AnthropicTests(unittest.TestCase):

    def test_launch_patch_picks_the_dsh_api_by_protocol(self):
        def api(protocol):
            entries = json.loads(launch_patch("m", "http://127.0.0.1:1", "人设", "C:/w", protocol=protocol))
            return next(entry for entry in entries if entry.get("id") == "llm-pi-ai")["config"]["providers"]["zhiji"]["api"]
        self.assertEqual(api("anthropic"), "anthropic-messages")
        self.assertEqual(api("chat_completions"), "openai-completions")
        with self.assertRaises(EngineError):
            api("gemini")

    def test_relay_speaks_anthropic_messages(self):
        seen = []

        class Response(io.BytesIO):
            status = 200
            headers = {"Content-Type": "text/event-stream"}

        def upstream(path, body, headers=None):
            seen.append((path, body, headers))
            return Response(b'event: message_start\ndata: {"type":"message_start","message":{"usage":{"input_tokens":7,"output_tokens":1}}}\n\n'
                            b'event: message_delta\ndata: {"type":"message_delta","usage":{"output_tokens":3}}\n\n')
        relay = ModelRelay(upstream, "low", "anthropic").start()
        self.addCleanup(relay.close)
        relay.images = [{"mime": "image/png", "data": "QUJD"}]
        self.assertFalse(relay.url.endswith("/v1"))
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        def post(key):
            body = {"model": "m", "thinking": {"type": "enabled", "budget_tokens": 1024},
                    "messages": [{"role": "user", "content": "你好"}]}
            request = urllib.request.Request(relay.url + "/v1/messages", data=json.dumps(body).encode(), method="POST",
                                             headers={"x-api-key": key, "anthropic-version": "2023-06-01",
                                                      "Content-Type": "application/json"})
            with opener.open(request, timeout=5) as response:
                return response.read()
        with self.assertRaises(urllib.error.HTTPError):
            post("wrong")
        self.assertIn(b"message_delta", post(relay.secret))
        path, body, headers = seen[-1]
        self.assertEqual(path, "/messages")
        self.assertEqual(headers, {"anthropic-version": "2023-06-01"})
        self.assertNotIn("thinking", body)
        self.assertNotIn("chat_template_kwargs", body)
        self.assertEqual(body["messages"][0]["content"][1],
                         {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "QUJD"}})
        deadline = time.monotonic() + 5
        while not relay.calls and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertEqual((relay.calls[-1]["inputTokens"], relay.calls[-1]["outputTokens"]), (7, 3))

    def test_gateway_upstream_passes_the_anthropic_headers(self):
        received = {}

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                received.update(path=self.path, version=self.headers.get("anthropic-version"),
                                auth=self.headers.get("Authorization"))
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        service = {"url": f"http://127.0.0.1:{server.server_port}/s/main-1", "protocol": "anthropic"}
        send = self_agent_reply.gateway_for(service, "self-trial-agent", "tok")
        send("/messages", {"model": "m"}, {"anthropic-version": "2023-06-01"}).read()
        self.assertEqual(received, {"path": "/s/main-1~self-trial-agent/messages", "version": "2023-06-01",
                                    "auth": "Bearer tok"})


class HistoryTests(unittest.TestCase):
    def test_habit_counts_my_reply_blocks_and_skips_ai_ones(self):
        rows = [{"time": 1, "side": "other", "text": "a"}, {"time": 2, "side": "self", "text": "好的"},
                {"time": 3, "side": "self", "text": "走"}, {"time": 4, "side": "other", "text": "b"},
                {"time": 5, "side": "self", "text": "AI 写的", "autoReply": True}, {"time": 6, "side": "other", "text": "c"},
                {"time": 7, "side": "self", "text": "嗯"}, {"time": 8, "side": "other", "text": "d"}]
        habit = habit_from_rows(rows)
        self.assertEqual(habit["blocks"], 2)
        self.assertEqual(habit["typicalCount"], 1.5)
        self.assertEqual(habit["p90Chars"], 3)

    def test_turn_times_come_from_core_history_newest_first(self):
        turns = [{"from": "friend", "text": "x"}, {"from": "friend", "text": "y"}]
        timed = timed_turns(turns, [{"time": 10}, {"time": 20}, {"time": 30}])
        self.assertEqual([turn["time"] for turn in timed], [20, 30])

    def test_core_history_reads_the_projected_tail(self):
        core = mock.Mock()
        core.history_status.return_value = {"watermark": {"seq": 3}}
        core.history_messages.return_value = {"messages": [
            {"seq": 1, "time": NOW - 3, "side": "other", "text": "吃了吗"},
            {"seq": 2, "time": NOW - 2, "side": "self", "text": "吃了", "autoReply": True},
            {"seq": 3, "time": NOW - 1, "side": "other", "text": "[图片]"}], "next": None}
        history = CoreHistory(core, "acct")
        messages = history.messages("friend-a", NOW, 10)
        self.assertEqual([row["from"] for row in messages], ["friend", "me", "friend"])
        self.assertTrue(messages[1]["autoReply"])
        self.assertEqual(history.messages("friend-a", NOW, 10, ["吃"])[0]["text"], "吃了吗")


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.core = Core({"friend-a": dialogue(prefix="好呀")})
        self.models = Models([json.dumps({"messages": [{"text": "好呀", "sendAsVoice": False}]}, ensure_ascii=False)])
        self.plugin = Plugin(core=self.core, data_dir=Path(self.temp.name), models=self.models, tasks=[], threads=[])
        self.service = Service(self.plugin)
        self.account = self.core.account
        self.service.build(self.account, "incremental")
        self.service.accounts[self.account][1].thread.join(5)
        count = mock.patch("self_trial.count_habit", return_value={"typical": 1, "source": "samples", "line": None})
        count.start()
        self.addCleanup(count.stop)

    def tearDown(self):
        self.service.close()
        self.temp.cleanup()


class ReviewFixTests(unittest.TestCase):

    def test_placeholder_message_asks_for_a_rewrite_and_is_dropped(self):
        from self_reply_agent import strip_placeholders
        output = checked_output({"decision": "reply", "messages": ["烟花！摸到了", "[表情]"]})
        self.assertTrue(any("占位文字" in reason for reason in rule_checks(output, 1_796_000_000_000, {})))
        self.assertEqual(strip_placeholders(output)["messages"], ["烟花！摸到了"])
        alone = strip_placeholders(checked_output({"decision": "reply", "messages": ["[动画表情]"]}))
        self.assertEqual((alone["decision"], alone["messages"]), ("skip", []))

    def test_relay_puts_pictures_on_the_first_user_message_once(self):
        from self_dsh import attach_images
        body = {"messages": [{"role": "system", "content": "s"}, {"role": "user", "content": "看图"},
                             {"role": "user", "content": "再看"}]}
        image = {"mime": "image/jpeg", "data": "QUJD"}
        attach_images(body, [image])
        attach_images(body, [image])
        first = body["messages"][1]["content"]
        self.assertEqual([part["type"] for part in first], ["text", "image_url"])
        self.assertEqual(first[1]["image_url"]["url"], "data:image/jpeg;base64,QUJD")
        self.assertEqual(body["messages"][2]["content"], "再看")

    def test_first_prompt_explains_pictures_and_relationship(self):
        turns = [{"from": "friend", "time": 1_796_000_000_000, "text": "[表情，画面见附图1]", "round": True}]
        text = first_prompt(turns, 1_796_000_005_000, "小周", {"relationship": "关系：同事"}, "暂无")
        self.assertIn("附上的第 N 张图片", text)
        self.assertIn("关系概况", text)
        plain = first_prompt([{**turns[0], "text": "在吗"}], 1_796_000_005_000, "小周", {}, "暂无")
        self.assertNotIn("附上的第 N 张图片", plain)

    def test_relationship_summary_reads_only_the_chat_before_the_cutoff(self):
        import self_relationship
        seen = []

        class Models:
            def generate(self, task, request, step=None):
                seen.append(json.loads(request["prompt"]))
                return {"text": json.dumps({"relation": "同事，常约饭", "closeness": "比较熟", "topics": ["吃饭", "加班"],
                                            "cautions": ""}, ensure_ascii=False)}
        rows = [{"time": 1_796_000_000_000 + index * 60_000, "from": "me" if index % 2 else "friend", "text": f"第{index}条"}
                for index in range(40)]
        cutoff = rows[30]["time"]
        value = self_relationship.build(Models(), None, "小周", rows, cutoff)
        self.assertEqual(value["text"], "关系：同事，常约饭；亲近程度：比较熟；常聊：吃饭、加班")
        self.assertNotIn("第30条", json.dumps(seen[0], ensure_ascii=False))
        self.assertIsNone(self_relationship.build(Models(), None, "小周", rows[:10], cutoff))
        with tempfile.TemporaryDirectory() as folder:
            cache = self_relationship.RelationshipCache(folder)
            cache.put("friend-a", {**value, "basedOn": cutoff})
            self.assertEqual(cache.fresh("friend-a", cutoff + 86_400_000)["text"], value["text"])
            self.assertIsNone(cache.fresh("friend-a", cutoff + 8 * 86_400_000))
            self.assertTrue(cache.claim("friend-a"))
            self.assertFalse(cache.claim("friend-a"))
            cache.release("friend-a")

    def test_tools_and_reply_prompt_carry_the_relationship(self):
        tools = ReplyTools(FakeHistory([]), lambda *args: [], {}, [], None, "friend-a", "小周", 1_796_000_000_000,
                           1_796_000_000_000, relationship="关系：同事")
        self.assertEqual(tools.t_get_relationship()["summary"], "关系：同事")


if __name__ == "__main__":
    unittest.main()


class SecondReviewTests(unittest.TestCase):

    STICKERS = [{"key": "a" * 32, "caption": "嘿嘿"}, {"key": "b" * 32, "caption": "累瘫"}]

    def test_system_prompt_follows_the_skip_setting_and_offers_only_available_fields(self):
        from self_reply_agent import SKIP_FORCE, SKIP_SMART, agent_system
        smart = agent_system()
        self.assertIn(SKIP_SMART, smart)
        self.assertNotIn(SKIP_FORCE, smart)
        self.assertNotIn('"sticker":1', smart)
        self.assertNotIn('"voice":true', smart)
        self.assertNotIn("{skip}", smart + agent_system(True, True, True))
        full = agent_system(force=True, stickers=True, voice=True)
        self.assertIn(SKIP_FORCE, full)
        self.assertIn('"messages":["一条消息","另一条消息"],"sticker":1}', full)
        self.assertIn('"voice":true', full)
        self.assertIn("省略了主语", smart)
        self.assertIn("表情包，只是对方表达情绪和语气的方式", smart)

    def test_output_keeps_voice_flags_and_a_sticker_alone_is_a_reply(self):
        value = checked_output(output(messages=["好呀", {"text": "我跟你说", "voice": True}], sticker=2))
        self.assertEqual((value["voice"], value["sticker"]), ([False, True], 2))
        alone = checked_output(output(messages=[], sticker=1))
        self.assertEqual((alone["decision"], alone["messages"], alone["sticker"]), ("reply", [], 1))
        from self_reply_agent import strip_placeholders
        kept = strip_placeholders(checked_output(output(messages=["[表情]"], sticker=1)))
        self.assertEqual((kept["decision"], kept["messages"], kept["voice"]), ("reply", [], []))
        skip = checked_output(output(decision="skip", reason="对方在生气", messages=["x"], sticker=1))
        self.assertEqual((skip["messages"], skip["voice"], skip["sticker"]), ([], [], None))

    def test_plan_sends_voice_only_when_allowed_and_the_sticker_last(self):
        from self_agent_reply import agent_plan
        value = checked_output(output(messages=["好呀", {"text": "我跟你说", "voice": True}], sticker=2))
        self.assertEqual(agent_plan(value, self.STICKERS, allow_voice=True)["messages"], [
            {"text": "好呀", "sendAsVoice": False}, {"text": "我跟你说", "sendAsVoice": True}, {"sticker": "b" * 32}])
        self.assertEqual([item.get("sendAsVoice") for item in agent_plan(value, self.STICKERS)["messages"]],
                         [False, False, None])
        self.assertEqual(agent_plan(checked_output(output(messages=[], sticker=1)), self.STICKERS),
                         {"messages": [{"sticker": "a" * 32}]})
        self.assertEqual(agent_plan(checked_output(output(sticker=9)), self.STICKERS)["messages"],
                         [{"text": "好啊", "sendAsVoice": False}])
        with self.assertRaises(Exception):
            agent_plan(checked_output(output(messages=[], sticker=9)), self.STICKERS)

    def test_brief_carries_recent_self_stickers_and_voice_habits(self):
        from self_agent_reply import agent_brief
        brief = agent_brief({"typicalCount": 2, "medianChars": 12}, "关系：同事", "身体：精力充沛", self.STICKERS,
                            "约 30% 的回复带表情", {"recentVoices": 1})
        self.assertEqual(brief["recentSelf"], "身体：精力充沛")
        self.assertEqual(brief["stickers"], [{"index": 1, "caption": "嘿嘿"}, {"index": 2, "caption": "累瘫"}])
        self.assertEqual((brief["stickerHabit"], brief["voiceHabits"]), ("约 30% 的回复带表情", {"recentVoices": 1}))
        bare = agent_brief({}, None, None, [], None, None)
        self.assertEqual(set(bare), {"myReplyHabit"})
        text = first_prompt([{"from": "friend", "time": NOW, "text": "休息得怎么样", "round": True}], NOW + 5000, "小周",
                            brief, "暂无")
        self.assertIn("friend.recentSelf 是程序根据本人最近两周自己发的消息整理的本人近况", text)


class FakeSession:
    """An ``AcpSession`` answering each prompt with the next scripted agent output."""
    answers = []

    def __init__(self, *args, **kwargs):
        self.messages, self.denied, self.session_id, self.prompts = [], [], None, []

    def request(self, method, params, timeout=None, cancelled=None):
        if method == "session/new":
            return {"sessionId": "s1"}
        if method == "session/prompt":
            self.prompts.append(params["prompt"][0]["text"])
            answer = FakeSession.answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            self.messages.append(json.dumps(answer, ensure_ascii=False))
        return {}

    def close(self):
        pass


class FakeRelay:
    def __init__(self, *args):
        self.url, self.secret, self.images, self.calls = "http://relay", "s", [], []

    def start(self):
        return self

    def close(self):
        pass


class ThirdReviewTests(unittest.TestCase):

    def run_agent(self, answers, force=False, quotes=False, check=None, voice=False):
        from self_reply_agent import ReplyAgent
        FakeSession.answers = list(answers)
        tools = ReplyTools(FakeHistory([]), lambda *a: [], {}, [], {}, "friend-a", "小周", NOW, NOW - DAY)
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch("self_reply_agent.AcpSession", FakeSession), mock.patch("self_reply_agent.ModelRelay", FakeRelay), \
                mock.patch("self_reply_agent.launch_patch", return_value="{}"):
            agent = ReplyAgent(folder, "upstream", "m", install=object(), force=force, quotes=quotes,
                               owner_check=check, voice=voice)
            return agent.run(tools, [{"from": "friend", "time": NOW, "text": "那你想做点什么呢", "round": True}],
                             NOW + 5000, "小周", {}, "暂无")

    def test_a_stringified_voice_discards_the_whole_draft_and_regenerates(self):
        bad = output(messages=["原稿第一条", json.dumps({"text": "原稿第二条", "voice": True}, ensure_ascii=False)])
        good = output(messages=[{"text": "一起去吧", "voice": True}])
        with mock.patch.object(FakeSession, "close", autospec=True) as close:
            result = self.run_agent([bad, good], voice=True)
        prompts = close.call_args.args[0].prompts
        self.assertEqual(len(prompts), 2)
        self.assertIn("回复控制字段", prompts[1])
        self.assertTrue(result["rewritten"])
        self.assertNotIn("原稿", str(result) + prompts[1])
        self.assertEqual(to_plan(result["output"], allow_voice=True),
                         {"messages": [{"text": "一起去吧", "sendAsVoice": True}]})

    def test_failed_or_malformed_replacement_blocks_even_a_forced_reply(self):
        bad = output(messages=["这句是本人发的"])
        for retry in (bad, {}, EngineError("timeout")):
            with self.subTest(retry=retry), self.assertRaises(SelfError) as caught:
                self.run_agent([bad, retry], force=True)
            self.assertEqual(caught.exception.code, "reply-check-failed")
            self.assertEqual(FakeSession.answers, [])
        with self.assertRaises(EngineError) as stopped:
            self.run_agent([bad, EngineError("cancelled")])
        self.assertEqual(stopped.exception.code, "cancelled")

    def test_draft_check_covers_bad_containers_clipping_and_removed_placeholders(self):
        for messages in ('{"text":"错误"}', ["好", {"text": {"voice": True}}],
                         ["好" * 501 + '{"voice":true}'], ["<thi", "[表情]", "nk>"]):
            with self.subTest(messages=messages):
                result = self.run_agent([output(messages=messages), output()])
                self.assertTrue(result["rewritten"])
                self.assertEqual(result["output"]["messages"], ["好啊"])
        clean = self.run_agent([output(messages=["发语音吗"])])
        self.assertFalse(clean["rewritten"])
        self.assertEqual(clean["checks"], [])

    def test_no_second_replacement_if_a_later_rewrite_leaks_again(self):
        bad = output(messages=['{"text":"不发"}'])
        with self.assertRaises(SelfError) as caught:
            self.run_agent([bad, output(messages=["长" * 60]), bad])
        self.assertEqual(caught.exception.code, "reply-check-failed")

    def test_check_applies_to_format_repair_forced_replies_and_style_rewrites(self):
        bad = output(messages=["<think>内部内容</think>"])
        for first, force in (({}, False), (output(decision="skip"), True), (output(messages=["长" * 60]), False)):
            with self.subTest(first=first):
                result = self.run_agent([first, bad, output()], force=force)
                self.assertTrue(result["rewritten"])
                self.assertEqual(result["output"]["messages"], ["好啊"])
                self.assertEqual(FakeSession.answers, [])
        with self.assertRaises(SelfError):
            self.run_agent([output(messages=["长" * 60]), bad, bad])

    def test_checker_respects_owner_handoff_and_rechecks_replacement(self):
        bad = output(messages=['{"text":"不发"}'])
        deferred = {**bad, "needsOwner": True}
        for answers in ([deferred], [bad, deferred]):
            result = self.run_agent(answers)
            self.assertTrue(result["output"]["needsOwner"])
            self.assertEqual(result["output"]["decision"], "skip")
        result = self.run_agent([bad, output()], check=lambda turns: (True, "本人决定"))
        self.assertEqual(result["output"]["decision"], "skip")

    def test_smart_setting_asks_needs_owner_first_and_force_does_not(self):
        from self_reply_agent import OWNER_FIELD, QUOTE_RULES, agent_system
        smart, force = agent_system(), agent_system(force=True)
        self.assertIn(OWNER_FIELD + '"decision"', smart)
        self.assertNotIn("needsOwner", force)
        self.assertIn("不要替本人认错、道歉、表态或许诺", smart)
        self.assertNotIn("{owner}", smart + force)
        self.assertIn(QUOTE_RULES, agent_system(quotes=True))
        self.assertNotIn("quoteTurn", smart)

    def test_a_reply_marked_needs_owner_is_never_sent(self):
        result = self.run_agent([output(needsOwner=True, messages=["你说得对，我错了", "我不再和她见面"])])
        self.assertEqual(result["output"]["decision"], "skip")
        self.assertEqual(result["output"]["messages"], [])
        self.assertTrue(result["output"]["reason"])
        self.assertEqual(to_plan(result["output"])["skip"], True)
        forced = self.run_agent([output(needsOwner=True, messages=["嗯"])], force=True)
        self.assertEqual(forced["output"]["messages"], ["嗯"])

    def test_a_rewrite_that_drops_the_reading_keeps_the_first_and_still_hands_over(self):
        long = "这件事我想了很久，" * 12
        result = self.run_agent([output(messages=[long]),
                                 {"decision": "reply", "needsOwner": True, "messages": ["好"]}])
        self.assertEqual(result["output"]["decision"], "skip")
        self.assertEqual(result["output"]["understanding"]["friendIntent"], "邀约")
        kept = self.run_agent([output(messages=[long]), {"decision": "reply", "messages": ["好"]}])
        self.assertEqual(kept["output"]["messages"], ["好"])
        self.assertEqual(kept["output"]["understanding"]["friendIntent"], "邀约")

    def test_a_separate_owner_check_stops_a_reply_the_agent_thought_was_fine(self):
        seen = []
        stop = lambda turns: (seen.append(turns[-1]["text"]) or (True, "对方在质问"))
        result = self.run_agent([output(needsOwner=False, messages=["抱歉，我以后不说了"])], check=stop)
        self.assertEqual((result["output"]["decision"], result["output"]["reason"]), ("skip", "对方在质问"))
        self.assertEqual(seen, ["那你想做点什么呢"])
        self.assertEqual(result["ownerCheck"], {"needsOwner": True, "reason": "对方在质问"})
        go = self.run_agent([output()], check=lambda turns: (False, "日常闲聊"))
        self.assertEqual(go["output"]["messages"], ["好啊"])
        broken = self.run_agent([output()], check=lambda turns: 1 / 0)
        self.assertEqual((broken["output"]["messages"], broken["ownerCheck"]), (["好啊"], {"error": "ZeroDivisionError"}))
        forced = self.run_agent([output()], force=True, check=stop)
        self.assertEqual((forced["output"]["messages"], forced["ownerCheck"]), (["好啊"], {}))

    def test_owner_check_asks_one_short_call_over_the_latest_turns(self):
        from self_reply_agent import OWNER_CHECK, owner_check
        models = Models([json.dumps({"needsOwner": True, "reason": "感情上的认真问题"}, ensure_ascii=False)])
        turns = [{"from": "me" if index % 2 else "friend", "text": f"第{index}句", "time": NOW} for index in range(20)]
        turns[-1]["round"] = True
        task = mock.Mock()
        self.assertEqual(owner_check(models, task, turns), (True, "感情上的认真问题"))
        request = models.requests[0]
        self.assertEqual(request["system"], OWNER_CHECK)
        self.assertFalse(request["options"]["thinking"])
        sent = request["prompt"]["conversation"]
        self.assertEqual((len(sent), sent[0]["text"], sent[-1]), (12, "第8句", {"from": "me", "text": "第19句", "round": True}))

    def test_rounds_that_may_send_voice_tell_both_calls_a_voice_request_is_not_for_the_owner(self):
        from self_reply_agent import OWNER_CHECK, OWNER_CHECK_VOICE, VOICE_RULES, agent_system, owner_check
        models = Models([json.dumps({"needsOwner": False, "reason": "想听语音"}, ensure_ascii=False)] * 2)
        turns = [{"from": "friend", "text": "能用语音介绍一下这个拼图吗", "time": NOW, "round": True}]
        self.assertEqual(owner_check(models, mock.Mock(), turns, voice=True), (False, "想听语音"))
        self.assertEqual(models.requests[0]["system"], OWNER_CHECK + OWNER_CHECK_VOICE)
        owner_check(models, mock.Mock(), turns)
        self.assertEqual(models.requests[1]["system"], OWNER_CHECK)
        self.assertIn("不算要本人亲自回", VOICE_RULES)
        self.assertIn(VOICE_RULES, agent_system(voice=True))
        self.assertNotIn("用本人的声音合成", agent_system())

    def test_quote_turn_becomes_the_friend_lines_message_id(self):
        from self_agent_reply import agent_plan
        targets = {2: "c" * 64}
        value = checked_output(output(messages=[{"text": "周六可以", "quoteTurn": 2}, {"text": "我说", "voice": True, "quoteTurn": 2},
                                                {"text": "好", "quoteTurn": 7}]))
        self.assertEqual(agent_plan(value, (), allow_voice=True, quote_targets=targets)["messages"], [
            {"text": "周六可以", "sendAsVoice": False, "quoteMessageId": "c" * 64},
            {"text": "我说", "sendAsVoice": True}, {"text": "好", "sendAsVoice": False}])
        from self_reply_agent import strip_placeholders
        kept = strip_placeholders(checked_output(output(messages=["[表情]", {"text": "行", "quoteTurn": 2}])))
        self.assertEqual((kept["messages"], kept["quotes"]), (["行"], [2]))

    def test_prompts_number_quotable_friend_lines_and_mark_my_quotes(self):
        from self_reply_agent import restart_prompt
        turns = [{"from": "me", "time": NOW - 60_000, "text": "去哪", "usedQuote": True},
                 {"from": "friend", "time": NOW, "text": "周六爬山吗", "round": True, "quoteTurn": 2}]
        first = json.loads(first_prompt(turns, NOW + 5000, "小周", {}, "暂无").split("\n", 1)[1])
        self.assertTrue(first["conversation"][0]["usedQuote"])
        self.assertEqual(first["conversation"][1]["quoteTurn"], 2)
        self.assertEqual(json.loads(restart_prompt(turns, NOW).split("\n", 2)[2])["conversation"][1]["quoteTurn"], 2)

    def test_production_agent_offers_quotes_only_when_core_marked_quotable_lines(self):
        job = AutoReply.__new__(AgentAutoReply)
        AutoReply.__init__(job, Plugin(core=Core({}), data_dir=Path("."), models=Models([]), tasks=[], threads=[]),
                           None, "acc", "friend-a",
                           [{"from": "friend", "text": "周六爬山吗", "quoteMessageId": "d" * 64, "round": True, "target": True}],
                           {}, "basic", "a" * 64, "execution")
        self.assertEqual(job.quote_targets, {1: "d" * 64})
        self.assertEqual(job.turns[0]["quoteTurn"], 1)


class RecencyTests(unittest.TestCase):

    def test_recency_reads_the_encoded_position(self):
        self.assertEqual(recency({"latest": '[1765000000123,"message__message_0.db",7]'}), 1765000000123)
        self.assertEqual(recency({"latest": [5, "s", 1]}), 5)
        for bad in (None, "", "not json", '["x"]', "[]"):
            self.assertEqual(recency({"latest": bad}), -1)

    def test_my_recent_messages_come_from_the_most_recent_chats(self):
        chats = [{"user": f"{index:04d}@openim", "name": f"店{index}", "latest": f'[{index},"s",1]'} for index in range(60)]
        chats.insert(30, {"user": "zz-friend", "name": "好友", "latest": '[999,"s",1]'})
        core = mock.Mock()
        core.history_conversations.side_effect = lambda account, after=None, limit=500: {
            "conversations": chats[int(after or 0):int(after or 0) + 25], "next": str(int(after or 0) + 25) if int(after or 0) + 25 < len(chats) else None}
        core.history_status.return_value = {"watermark": {"seq": 1}}
        core.history_messages.side_effect = lambda account, user, after=None, limit=200: {"messages": [
            {"seq": 1, "time": NOW - DAY, "side": "self", "text": "说给" + user}], "next": None}
        history = CoreHistory(core, "acct")
        recent = history.my_recent(NOW - 7 * DAY, NOW)
        read = {row["text"].removeprefix("说给") for row in recent}
        self.assertIn("zz-friend", read)
        self.assertNotIn("0000@openim", read)
        self.assertEqual(len(read), 40)
        history.my_messages(NOW - 7 * DAY, NOW, ["说给"], 5)
        self.assertEqual(core.history_conversations.call_count, 3)


class RecallTimingTests(unittest.TestCase):

    def test_recall_names_the_step_that_failed(self):
        import numpy
        import self_semantic
        self.enterContext(mock.patch.object(self_semantic, "numerical_runtime", return_value=numpy))

        class Core:
            def embedding_status(self, account):
                raise OSError("timed out")
        result = self_semantic.recall(Core(), mock.Mock(), "acct", "火锅", "src", NOW)
        self.assertFalse(result["used"])
        self.assertEqual(result["timings"]["skipped"], "not-ready")
        self.assertIn("statusMs", result["timings"])
        with mock.patch.object(self_semantic, "model_info", return_value={"modelId": "m"}), \
                mock.patch.object(self_semantic, "VectorStore") as store:
            store.return_value.counts.return_value = {"indexedSamples": 3}
            core = mock.Mock()
            core.embed.side_effect = TimeoutError()
            result = self_semantic.recall(core, mock.Mock(), "acct", "火锅", "src", NOW)
        self.assertEqual(result["timings"]["failed"], "embed:TimeoutError:")
        self.assertEqual(set(result["timings"]) - {"failed"}, {"statusMs", "countMs", "embedMs"})


class RecentSelfTests(unittest.TestCase):
    """本人近况 (self_recent): the user's own messages of the last two weeks before a cutoff, one cache per account."""

    def test_summary_reads_only_the_users_messages_of_the_two_weeks_before_the_cutoff(self):
        import self_recent
        seen = []

        class Models:
            def generate(self, task, request, step=None):
                seen.append((step, json.loads(request["prompt"])))
                return {"text": json.dumps({"health": "昨晚睡得好，今天精力充沛", "work": "最近很忙", "plans": "",
                                            "mood": "不确定", "events": "被税了4000多"}, ensure_ascii=False)}
        rows = [{"time": NOW - 20 * DAY, "chat": "私聊·甲", "text": "太早了不该读"}]
        rows += [{"time": NOW - DAY + index * 60_000, "chat": "私聊·乙", "text": f"今天起床很有精神{index}"} for index in range(12)]
        rows += [{"time": NOW + 1, "chat": "私聊·乙", "text": "截止之后"}]
        value = self_recent.build(Models(), None, rows, NOW)
        self.assertEqual(value["text"], "身体：昨晚睡得好，今天精力充沛；工作和忙闲：最近很忙；最近的事：被税了4000多")
        step, payload = seen[0]
        self.assertEqual(step, "self-recent")
        joined = "\n".join(payload["lines"])
        self.assertNotIn("太早了", joined)
        self.assertNotIn("截止之后", joined)
        self.assertIn("私聊·乙：今天起床很有精神0", joined)
        self.assertIsNone(self_recent.build(Models(), None, rows[:5], NOW))

    def test_cache_is_usable_for_three_days_and_rebuilt_after_twenty_hours(self):
        from self_recent import KEY, RecentCache
        with tempfile.TemporaryDirectory() as folder:
            cache = RecentCache(folder)
            self.assertTrue(cache.stale(NOW))
            self.assertIsNone(cache.usable(NOW))
            cache.put(KEY, {"text": "身体：精力充沛", "builtAt": NOW, "basedOn": NOW})
            self.assertEqual(cache.usable(NOW + DAY), "身体：精力充沛")
            self.assertFalse(cache.stale(NOW + 19 * 3600_000))
            self.assertTrue(cache.stale(NOW + 21 * 3600_000))
            self.assertIsNone(cache.usable(NOW + 3 * DAY + 1))


class GatewayTests(unittest.TestCase):

    def test_the_main_service_url_becomes_the_service_and_step_path(self):
        import http.server
        seen = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                seen.append((self.path, self.headers.get("Authorization"),
                             json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")

            def log_message(self, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        service = {"url": f"http://127.0.0.1:{server.server_port}/s/main-1", "protocol": "chat_completions"}
        send = self_agent_reply.gateway_for(service, "self-trial-agent", "execution-token")
        with send("/chat/completions", {"model": "m"}) as response:
            self.assertEqual(response.status, 200)
        self.assertEqual(seen, [("/s/main-1~self-trial-agent/chat/completions", "Bearer execution-token", {"model": "m"})])

    def test_a_url_without_a_service_is_an_engine_error(self):
        with self.assertRaises(EngineError):
            self_agent_reply.gateway_for({"url": "http://127.0.0.1:1/v1"}, "self-auto-reply-agent", "t")


class TrialAgentTests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.core = Core({"friend-a": dialogue(prefix="好呀"), "friend-b": dialogue(prefix="嗯")})
        self.models = Models([json.dumps({"messages": ["好呀"]}, ensure_ascii=False)])
        self.plugin = Plugin(core=self.core, data_dir=Path(self.temp.name), models=self.models, tasks=[], threads=[])
        self.service = Service(self.plugin)
        self.account = self.core.account
        self.service.build(self.account, "incremental")
        self.service.accounts[self.account][1].thread.join(5)
        count = mock.patch("self_trial.count_habit", return_value={"typical": 1, "source": "samples", "line": None})
        count.start()
        self.addCleanup(count.stop)
        self.core.plugin_settings = {"analysisDepth": "standard", "replyDepth": "basic", "analysisGrain": "6"}
        runnable = mock.patch("self_service.agent_runnable", return_value=True)
        runnable.start()
        self.addCleanup(runnable.stop)

    def tearDown(self):
        self.service.close()
        self.temp.cleanup()

    def trial(self, params):
        started = self.service.reply(self.account, params)
        for thread in self.plugin.threads:
            thread.join(5)
        return self.service.reply_status(self.account), started

    def messages(self):
        return [{"from": "friend", "text": "周末出来玩吗"}, {"from": "me", "text": "去哪"}, {"from": "friend", "text": "爬山"},
                {"from": "friend", "text": "你脚好了吗"}]

    def test_the_trial_uses_the_agent_by_default_and_shows_its_quotes(self):
        plan = {"messages": [{"text": "好了", "sendAsVoice": False,
                              "quoteMessageId": self_agent_reply.TRIAL_QUOTE_ID.format(4)},
                             {"text": "走起", "sendAsVoice": False}]}
        with mock.patch.object(self_agent_reply.AgentTrial, "_agent", return_value=plan) as agent:
            done, _ = self.trial({"messages": self.messages()})
        agent.assert_called_once()
        self.assertEqual(done["state"], "done", done)
        self.assertEqual(done["result"], {"messages": ["好了", "走起"], "quotes": [4, None]})
        job = self.service.trials[self.account]
        self.assertIsNone(job.user)
        self.assertEqual(job.quote_targets, {1: "0" * 63 + "1", 3: "0" * 63 + "3", 4: "0" * 63 + "4"})
        self.assertEqual([turn.get("quoteTurn") for turn in job.turns], [1, None, 3, 4])

    def test_a_chosen_friend_is_the_agent_round_friend(self):
        with mock.patch.object(self_agent_reply.AgentTrial, "_agent", return_value={"messages": [
                {"text": "好", "sendAsVoice": False}]}):
            done, _ = self.trial({"messages": self.messages(), "user": "friend-a"})
        self.assertEqual(done["result"], {"messages": ["好"]})
        self.assertEqual(self.service.trials[self.account].user, "friend-a")
        self.assertIn("friend-a", self.core.prepares)

    def test_a_skipped_round_says_so(self):
        with mock.patch.object(self_agent_reply.AgentTrial, "_agent", return_value={"skip": True, "reason": "吵架，需要本人"}):
            done, _ = self.trial({"messages": self.messages()})
        self.assertEqual(done["result"], {"messages": [], "skip": True, "reason": "吵架，需要本人"})

    def test_a_sticker_becomes_the_trial_sticker_key(self):
        key = "a" * 32
        with mock.patch.object(self_agent_reply.AgentTrial, "_agent", return_value={"messages": [
                {"text": "好", "sendAsVoice": False}, {"sticker": key}]}):
            done, _ = self.trial({"messages": self.messages(), "stickers": [{"key": key, "caption": "开心"}]})
        self.assertEqual(done["result"], {"messages": ["好"], "stickerKey": key})

    def test_the_single_setting_and_evaluations_keep_the_single_call_trial(self):
        for params, settings in (({}, {"replyEngine": "single"}), ({"beforeTimeMs": NOW}, {})):
            with self.subTest(params=params, settings=settings):
                self.core.plugin_settings.update(settings)
                with mock.patch.object(self_agent_reply.AgentTrial, "_agent") as agent:
                    self.trial({"messages": self.messages(), **params})
                agent.assert_not_called()
                self.assertNotIsInstance(self.service.trials[self.account], self_agent_reply.AgentTrial)
                self.core.plugin_settings.pop("replyEngine", None)

    def test_without_a_friend_the_friend_lookups_find_nothing(self):
        history = CoreHistory(self.core, self.account)
        self.assertEqual(history.messages(None, NOW, 10), [])
        self.assertIn("没有选择具体好友", history.relationship(None, NOW)["note"])
        self.assertEqual(history.habit(None, NOW)["blocks"], 0)

    def test_without_a_runnable_agent_the_trial_stays_the_single_call_trial(self):
        with mock.patch("self_service.agent_runnable", return_value=False), \
                mock.patch.object(self_agent_reply.AgentTrial, "_agent") as agent:
            self.trial({"messages": self.messages()})
        agent.assert_not_called()
        self.assertNotIsInstance(self.service.trials[self.account], self_agent_reply.AgentTrial)

    def test_the_agent_runs_only_behind_the_gateway_with_the_harness_installed(self):
        plugin = mock.Mock(app_root=None)
        cases = (({"url": "http://127.0.0.1:9/s/main", "protocol": "chat_completions"}, object(), True),
                 ({"url": "http://127.0.0.1:9/s/main", "protocol": "anthropic"}, object(), True),
                 ({"url": "http://127.0.0.1:9/s/main", "protocol": "gemini"}, object(), False),
                 ({"contextTokens": 1}, object(), False),
                 ({"url": "http://127.0.0.1:9/s/main", "protocol": "ollama"}, None, False))
        for service, install, runnable in cases:
            plugin.models.service.return_value = service
            with self.subTest(service=service), mock.patch("self_agent_reply.harness_install", return_value=install):
                self.assertIs(self_agent_reply.agent_runnable(plugin), runnable)

    def test_trial_friends_are_private_chats_most_recent_first(self):
        pages = {None: {"conversations": [{"user": "a-old", "name": "老友", "isGroup": False, "latest": '[5,"s",1]'},
                                          {"user": "b@chatroom", "name": "群", "isGroup": True, "latest": '[9,"s",1]'}],
                        "next": "t:2"},
                 "t:2": {"conversations": [{"user": "c-none", "name": "", "isGroup": False, "latest": None},
                                           {"user": "d-new", "name": "新友", "isGroup": False, "latest": '[8,"s",1]'}],
                         "next": None}}
        self.core.history_conversations = lambda account, after=None, limit=500: pages[after]
        self.assertEqual(self.service.trial_friends(self.account)["friends"],
                         [{"user": "d-new", "name": "新友"}, {"user": "a-old", "name": "老友"}, {"user": "c-none", "name": "c-none"}])

    def test_an_engine_failure_falls_back_to_the_single_call_kernel_in_trial_shape(self):
        self.plugin.models = Models([json.dumps({"messages": [{"text": "好了", "sendAsVoice": False, "quoteTurn": 1,
                                                              "answers": [3, 4]}]},
                                                ensure_ascii=False)])
        with mock.patch.object(self_agent_reply.AgentTrial, "_agent", side_effect=EngineError("engine-missing")):
            done, _ = self.trial({"messages": self.messages()})
        self.assertEqual(done["state"], "done", done)
        self.assertEqual((done["engine"], done["engineFallback"]), ("single", "engine-missing"))
        self.assertEqual(done["result"], {"messages": ["好了"], "quotes": [1]})
