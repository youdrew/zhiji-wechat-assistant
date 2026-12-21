"""Synthetic structured-output compatibility without inventing reply content or evidence.

Copyright 2026 Know Your Friends contributors. SPDX-License-Identifier: Apache-2.0"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from prompts import SUGGESTIONS_SYSTEM, SYSTEM, InsightError, correction_instruction, material, parse_reply_candidates, \
    parse_result, target_source_ids
from kyf_plugin.reply_rules import POINT_ACTION_ONLY, POINT_ACTION_TEXT, ROUND_RULES


TARGET = "synthetic-target"


class StructuredOutputTests(unittest.TestCase):
    def setUp(self):
        self.rows = [self.row("synthetic-previous", 1), self.row(TARGET, 2)]
        self.prompt, self.sources = material(self.rows, [TARGET], [], {}, 10000)
        self.target_source = json.loads(self.prompt)["targetSourceIds"][TARGET]
        self.previous_source = next(key for key, source in self.sources.items()
                                    if source.get("messageId") == "synthetic-previous")
        self.analysis = {"summary": "一句合成原意", "meaning": "结合合成语境理解",
                         "uncertainty": "仍需对方补充", "responseDirection": "可以自然回应",
                         "evidenceIds": [self.target_source]}
        self.replies = {"replies": [{"label": "简短", "text": "好呀，慢慢来。"},
                                    {"label": "关心", "text": "需要我帮忙吗？"},
                                    {"label": "接话", "text": "那我们晚点再聊。"}]}

    @staticmethod
    def row(message_id, number):
        return {"msg_id": message_id, "side": "other", "sender_id": "synthetic-friend",
                "kind": "text", "text": "合成测试原文", "time_ms": number * 1000, "raw": "{}"}

    def result_text(self, item=None):
        return json.dumps({"analysis": self.analysis if item is None else item}, ensure_ascii=False)

    def test_initial_prompt_names_actual_target_sources_and_no_invented_example_id(self):
        payload = json.loads(self.prompt)
        self.assertEqual(payload["targetSourceIds"], {TARGET: self.target_source})
        self.assertEqual(self.sources[self.target_source]["kind"], "chat")
        self.assertEqual(self.sources[self.target_source]["messageId"], TARGET)
        self.assertEqual(payload["contextWindow"], {"availableMessages": 2, "includedMessages": 2, "omittedMessages": 0})
        self.assertNotIn('"c1"', SYSTEM)
        self.assertIn("targetSourceIds", SYSTEM)

    def test_plain_bom_and_whole_json_fences_preserve_exact_validated_result(self):
        original = self.result_text()
        expected = parse_result(original, [TARGET], self.sources)
        for wrapper in (" \n{}\n ", "\ufeff{}", "```json\n{}\n```", "```JSON\r\n{}\r\n```", "```\n{}\n```"):
            with self.subTest(wrapper=wrapper):
                self.assertEqual(parse_result(wrapper.format(original), [TARGET], self.sources), expected)
        self.assertEqual(expected[TARGET]["evidence"], [{key: value for key, value in self.sources[self.target_source].items()
                                                      if key != "sourceId"}])

    def test_surrounding_prose_multiple_values_or_broken_fences_are_not_salvaged(self):
        original = self.result_text()
        for text in ("说明：" + original, original + "\n以上是结果", original + original,
                     "```json\n" + original, "```javascript\n" + original + "\n```",
                     "```json\n" + original + "\n```\n```json\n{}\n```", original[:-1]):
            with self.subTest(text=text[:35]), self.assertRaises(InsightError) as error:
                parse_result(text, [TARGET], self.sources)
            self.assertEqual(error.exception.code, "invalid-output")

    def test_duplicate_json_keys_are_rejected_instead_of_silently_picking_one(self):
        valid = self.result_text()
        cases = [valid.replace('"analysis":', '"analysis":{},"analysis":', 1),
                 valid.replace('"evidenceIds":', '"evidenceIds":["invented"],"evidenceIds":', 1),
                 valid.replace('"summary":', '"summary":"重复","summary":', 1)]
        for text in cases:
            with self.subTest(text=text[:55]), self.assertRaises(InsightError):
                parse_result(text, [TARGET], self.sources)

    def test_invented_mismatched_duplicate_or_missing_target_citations_stay_invalid(self):
        for evidence in (["c1"], [TARGET], [self.previous_source], [self.target_source, "not-in-input"],
                         [self.target_source, self.target_source], [], "s1", [1], [" " + self.target_source]):
            with self.subTest(evidence=evidence), self.assertRaises(InsightError):
                parse_result(self.result_text({**self.analysis, "evidenceIds": evidence}), [TARGET], self.sources)
        observation = {"kind": "observation", "messageId": TARGET, "text": "合成观察", "sourceLabel": "模型观察"}
        with self.assertRaises(InsightError):
            parse_result(self.result_text({**self.analysis, "evidenceIds": ["visual"]}), [TARGET],
                         {**self.sources, "visual": observation})

    def test_wrong_target_missing_fields_and_empty_content_are_not_filled_in(self):
        for item in ({**self.analysis, "messageId": TARGET}, {**self.analysis, "meaning": " "},
                     {**self.analysis, "summary": "长" * 161}, {**self.analysis, "summary": None},
                     {key: value for key, value in self.analysis.items() if key != "uncertainty"}):
            with self.subTest(item=item), self.assertRaises(InsightError):
                parse_result(self.result_text(item), [TARGET], self.sources)
        for value in ({"analyses": [self.analysis]}, {"analysis": [self.analysis]},
                      {"analysis": self.analysis, "extra": 1}):
            with self.subTest(value=list(value)), self.assertRaises(InsightError):
                parse_result(json.dumps(value), [TARGET], self.sources)

    def test_round_analysis_cites_any_target_and_is_saved_under_the_anchor(self):
        rows = [self.row("synthetic-previous", 1), self.row("round-first", 2), self.row(TARGET, 3)]
        prompt, sources = material(rows, ["round-first", TARGET], [], {}, 10000)
        first = json.loads(prompt)["targetSourceIds"]["round-first"]
        result = parse_result(self.result_text({**self.analysis, "evidenceIds": [first]}),
                              ["round-first", TARGET], sources, anchor=TARGET)
        self.assertEqual(list(result), [TARGET])
        self.assertEqual(result[TARGET]["evidence"][0]["messageId"], "round-first")
        previous = next(key for key, source in sources.items() if source.get("messageId") == "synthetic-previous")
        with self.assertRaises(InsightError):
            parse_result(self.result_text({**self.analysis, "evidenceIds": [previous]}),
                         ["round-first", TARGET], sources, anchor=TARGET)

    def test_correction_uses_only_available_reference_ids_without_source_text(self):
        instruction = correction_instruction("analysis", [TARGET], self.sources)
        references = json.loads(instruction.split("允许的来源编号：", 1)[1])
        self.assertEqual(references, {"targetSourceIds": {TARGET: self.target_source},
                                      "allowedSourceIds": list(self.sources)})
        self.assertNotIn("合成测试原文", instruction)
        self.assertIn("只引用目标 chat 来源", instruction)
        self.assertIn("恰好三个不同方案", correction_instruction("suggestions", [TARGET], self.sources))
        with self.assertRaises(ValueError):
            correction_instruction("other", [TARGET], self.sources)

    def test_complete_reply_fences_keep_text_labels_and_linebreaks(self):
        self.replies["replies"][0]["text"] = "好呀，\n慢慢来。"
        original = json.dumps(self.replies, ensure_ascii=False)
        expected = [{**reply, "messages": [reply["text"]]} for reply in self.replies["replies"]]
        for wrapped in (original, "\ufeff" + original, "```json\n" + original + "\n```"):
            with self.subTest(wrapped=wrapped[:15]):
                self.assertEqual(parse_reply_candidates(wrapped), expected)

    def test_multi_message_plans_keep_order_and_join_for_the_whole_draft(self):
        plans = {"replies": [{"label": "干脆答应", "messages": ["可以啊", "周六下午？"]},
                             {"label": "先聊书", "messages": ["书怎么样"]},
                             {"label": "问细节", "messages": [" 哪家店呀 ", "远不远", "几点"]}]}
        result = parse_reply_candidates(json.dumps(plans, ensure_ascii=False))
        self.assertEqual(result[0], {"label": "干脆答应", "text": "可以啊\n周六下午？", "messages": ["可以啊", "周六下午？"]})
        self.assertEqual(result[2]["messages"], ["哪家店呀", "远不远", "几点"])
        self.assertEqual(parse_reply_candidates(json.dumps({"replies": result}, ensure_ascii=False)), result)
        for broken in ([], ["一"] * 6, [""], [1], "一句"):
            plans["replies"][1]["messages"] = broken
            with self.subTest(broken=broken), self.assertRaises(InsightError):
                parse_reply_candidates(json.dumps(plans, ensure_ascii=False))

    def test_reply_points_never_reject_the_plans_and_are_left_out_of_them(self):
        self.assertIn(ROUND_RULES, SUGGESTIONS_SYSTEM)
        self.assertIn('"points":[{"sourceId"', SUGGESTIONS_SYSTEM)
        self.assertIn(POINT_ACTION_TEXT, SUGGESTIONS_SYSTEM)
        self.assertIn(POINT_ACTION_ONLY, SUGGESTIONS_SYSTEM)
        rows = [self.row("synthetic-previous", 1), self.row("round-first", 2), self.row(TARGET, 3)]
        prompt, sources = material(rows, ["round-first", TARGET], [], {}, 10000)
        targets = target_source_ids(["round-first", TARGET], sources)
        self.assertEqual(targets, list(json.loads(prompt)["targetSourceIds"].values()))
        old = parse_reply_candidates(json.dumps(self.replies, ensure_ascii=False), targets)
        points = [{"sourceId": targets[0], "action": "skip"}, {"sourceId": targets[1], "action": "reply"}]
        text = json.dumps({"points": points, **self.replies}, ensure_ascii=False)
        self.assertEqual(parse_reply_candidates(text, targets), old)
        self.assertEqual(parse_reply_candidates(text), old)
        broken = [[], points[:1], [points[0], points[0]], [{**points[0], "action": "later"}, points[1]],
                  [{**points[0], "note": "多余"}, points[1]], [{"sourceId": 1, "action": "reply"}, points[1]],
                  [points[0], {"sourceId": "s99", "action": "reply"}], "s1"]
        for value in broken:
            with self.subTest(points=value):
                self.assertEqual(parse_reply_candidates(
                    json.dumps({"points": value, **self.replies}, ensure_ascii=False), targets), old)
        instruction = correction_instruction("suggestions", ["round-first", TARGET], sources)
        self.assertIn("先写 points", instruction)
        self.assertIn(POINT_ACTION_ONLY, instruction)
        self.assertIn("sourceId 只能用：" + "、".join(targets), instruction)

    def test_incomplete_duplicate_or_ambiguous_replies_are_never_repaired_locally(self):
        cases = [json.dumps({"replies": self.replies["replies"][:2]}),
                 json.dumps({"replies": ["相同", "相同", "不同"]}),
                 json.dumps({"replies": [{"text": "缺标签"}, *self.replies["replies"][1:]]}),
                 json.dumps(self.replies).replace('"replies":', '"replies":[],"replies":', 1),
                 "说明：" + json.dumps(self.replies), json.dumps(self.replies) + "{}"]
        for text in cases:
            with self.subTest(text=text[:40]), self.assertRaises(InsightError) as error:
                parse_reply_candidates(text)
            self.assertEqual(error.exception.code, "invalid-suggestions")

    def test_response_limits_and_non_json_constants_are_not_relaxed(self):
        for text in (None, " " * 64001, "[" * 2000):
            with self.subTest(text_type=type(text).__name__), self.assertRaises(InsightError):
                parse_result(text, [TARGET], self.sources)
        for text in (None, " " * 16001, '{"replies":[NaN,Infinity,-Infinity]}'):
            with self.subTest(text_type=type(text).__name__), self.assertRaises(InsightError):
                parse_reply_candidates(text)


class AiSentLineTests(unittest.TestCase):

    def test_ai_sent_lines_are_labelled_not_attributed_to_me(self):
        from prompts import format_line, message_hash, row_from_view
        from worker import research_turns
        view = {"id": "m1", "seq": 1, "sortKey": "k", "side": "self", "kind": "text", "text": "代发的话",
                "time": 1000, "raw": "{}", "autoReply": True}
        ai, mine = row_from_view(view), row_from_view({**view, "id": "m2", "seq": 2, "text": "我写的"})
        mine.pop("autoReply")
        self.assertIn("AI代发（不是我本人的话）: 代发的话", format_line(ai))
        self.assertIn("我: 我写的", format_line(mine))
        self.assertEqual(message_hash(ai), message_hash({**ai, "autoReply": False}), "the hash is unchanged")
        friend = {**row_from_view({**view, "id": "m3", "seq": 3, "side": "other", "text": "好"}), "kind": "text"}
        self.assertEqual(research_turns([ai, mine, friend]),
                         [{"from": "me", "text": "代发的话", "autoReply": True}, {"from": "me", "text": "我写的"},
                          {"from": "friend", "text": "好"}])


if __name__ == "__main__":
    unittest.main()
