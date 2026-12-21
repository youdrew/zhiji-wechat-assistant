"""依恋时间线: the instrument, how a period gets its relationship, and what stays apart from 性格时间线."""
import datetime
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "plugin-sdk/python"), str(ROOT / "plugins/kyf.self-analysis/backend")]
import self_attachment
from self_attachment import (INNER, ITEMS, SCALES, AttachmentAnswers, Relationship, attachment_detail, attachment_type, save_attachment_edit,
                             attachment_view, candidates, resolve_targets, sample, save_target, target_choices)
from self_contracts import SelfError
from self_periods import OUTPUT_FORMAT_NOTE, PeriodStore, factor_score, load_terms, parse_answer
from self_store import Store


def ms(year, month, day=10, hour=12):
    return int(datetime.datetime(year, month, day, hour).timestamp() * 1000)


class Corpus:
    """The two queries the job needs, over plain rows; ``chats`` maps user to (name, is_group)."""

    def __init__(self, rows, chats):
        self.lines, self.chats = rows, chats

    def rows(self, query, values=()):
        if "min(time_ms)" in query:
            times = [row["time_ms"] for row in self.lines]
            return [{"first": min(times), "last": max(times)}]
        if "FROM profile_corpus_conversations" in query:
            group = 1 if "is_group=1" in query else 0
            return [{"user": user, "name": name} for user, (name, is_group) in self.chats.items() if is_group == group]
        if "count(*) n" in query:
            *users, start, end = values
            return [{"n": sum(1 for row in self.lines if row["user"] in users and start <= row["time_ms"] < end)}]
        words, (start, end, limit) = values[:-3], values[-3:]
        found = {}
        for row in self.lines:
            if start <= row["time_ms"] < end and not self.chats[row["user"]][1]:
                entry = found.setdefault(row["user"], {"user": row["user"], "name": self.chats[row["user"]][0], "lines": 0, "hits": 0})
                entry["lines"] += 1
                entry["hits"] += any(word.strip("%") in row["text"] for word in words)
        key = (lambda row: (-row["hits"], -row["lines"])) if "hits DESC" in query else (lambda row: -row["lines"])
        return sorted(found.values(), key=key)[:limit]

    def messages_between(self, start, end):
        return [dict(row) for row in self.lines if start <= row["time_ms"] < end]

    def around(self, identifier, before=3, after=2):
        return {"before": [], "after": []}


def line(index, user, text, when, name="合成对象"):
    return {"id": f"m{index}", "user": user, "name": name, "time_ms": when, "text": text}


def chat(user, count, intimate, when, name="合成对象"):
    rows = [line(f"{user}{index}", user, "宝宝晚安" if index < intimate else f"今天吃了第 {index} 顿饭", when + index * 3600000, name)
            for index in range(count)]
    return rows


CHATS = {"lover": ("合成对象", 0), "friend": ("合成朋友", 0), "room": ("合成群", 1)}


class Models:
    def __init__(self, reply=None):
        self.requests, self.lock = [], threading.Lock()
        self.reply = reply or json.dumps({"votes": [{"i": 1, "s": 2, "k": "自述"}, {"i": 2, "s": 1, "k": "自述"}],
                                          "answer": 4, "confidence": "中", "why": "合成"})

    def service(self):
        return {"contextTokens": 32768}

    def generate(self, context, request, step=None):
        with self.lock:
            self.requests.append(request)
        return {"text": self.reply}


def fresh_store(test):
    directory = tempfile.TemporaryDirectory()
    test.addCleanup(directory.cleanup)
    store = Store(Path(directory.name), "synthetic")
    test.addCleanup(store.close)
    return store


class Instrument(unittest.TestCase):
    def test_every_item_scores_one_dimension_with_the_observation_keys(self):
        self.assertEqual(sorted(abs(item) for keys in SCALES.values() for item in keys), sorted(ITEMS))
        self.assertEqual(SCALES["att_avo"], (-1, -2, -3, 4))
        self.assertEqual(set(load_terms("interaction-terms.json")), set(ITEMS))

    def test_reverse_items_count_toward_avoidance(self):
        rows = [{"item": item, "pass": 0, "answer": 5 if item <= 3 else 1, "users": ["lover"]} for item in range(1, 5)]
        self.assertEqual(factor_score(rows, "att_avo", SCALES)["score"], 1)

    def test_worry_needs_the_users_own_words(self):
        behaviour = json.dumps({"votes": [{"i": 1, "s": 2, "k": "行为"}, {"i": 2, "s": 2, "k": "行为"}], "answer": 5})
        self.assertIsNone(parse_answer(8, {1, 2}, INNER)(behaviour)["answer"])
        self.assertEqual(parse_answer(1, {1, 2}, INNER)(behaviour)["answer"], 5)

    def test_the_prompt_keeps_what_happens_inside_the_relationship(self):
        self.assertIn("吵架、冷战、失联", self_attachment.SYSTEM)
        for word in ("发起次数", "活跃度", "自答"):
            self.assertNotIn(word, self_attachment.SYSTEM)

    def test_every_scored_period_gets_one_type(self):
        settled = lambda score: {"score": score, "low": score - .1, "high": score + .1}
        self.assertEqual(attachment_type({"att_anx": settled(4), "att_avo": settled(2)}), "焦虑")
        self.assertEqual(attachment_type({"att_anx": settled(2), "att_avo": settled(2)}), "安全")
        self.assertEqual(attachment_type({"att_anx": settled(4), "att_avo": settled(4)}), "恐惧")
        self.assertEqual(attachment_type({"att_anx": settled(3.04), "att_avo": settled(2.96)}), "焦虑")
        self.assertEqual(attachment_type({"att_anx": settled(3), "att_avo": settled(3)}), "恐惧")
        self.assertEqual(attachment_type({"att_anx": {"score": None}, "att_avo": settled(2)}), "")


class Targets(unittest.TestCase):
    def setUp(self):
        self.store = fresh_store(self)
        self.corpus = Corpus(chat("lover", 200, 30, ms(2026, 2)) + chat("friend", 300, 2, ms(2026, 3), "合成朋友") +
                             chat("room", 300, 100, ms(2026, 4), "合成群"), CHATS)

    def test_the_chat_with_the_most_intimate_lines_is_proposed_and_awaits_confirmation(self):
        targets = resolve_targets(self.store, self.corpus)
        self.assertEqual(targets["2026H1"], {"users": [{"user": "lover", "name": "合成对象"}], "confirmed": False})

    def test_a_few_warm_words_do_not_make_a_relationship(self):
        corpus = Corpus(chat("friend", 300, 9, ms(2026, 3), "合成朋友"), CHATS)
        self.assertEqual(resolve_targets(self.store, corpus)["2026H1"]["users"], [])

    def test_an_empty_automatic_proposal_is_revisited_after_new_messages(self):
        corpus = Corpus(chat("lover", 200, 9, ms(2026, 2)), CHATS)
        self.assertEqual(resolve_targets(self.store, corpus)["2026H1"]["users"], [])
        corpus.lines += chat("lover", 20, 20, ms(2026, 4))
        self.assertEqual(resolve_targets(self.store, corpus)["2026H1"]["users"][0]["user"], "lover")
        save_target(self.store, corpus, "2026H1", [])
        self.assertEqual(resolve_targets(self.store, corpus)["2026H1"]["users"], [])

    def test_a_group_is_never_offered(self):
        self.assertNotIn("room", [row["user"] for row in candidates(self.corpus, "2026H1")])

    def test_choices_also_list_the_busiest_chats_without_intimate_words(self):
        users = [row["user"] for row in target_choices(self.corpus, "2026H1")["chats"]]
        self.assertEqual(users, ["lover", "friend"])

    def test_a_saved_choice_survives_the_next_run(self):
        resolve_targets(self.store, self.corpus)
        save_target(self.store, self.corpus, "2026H1", ["friend"])
        self.assertEqual(resolve_targets(self.store, self.corpus)["2026H1"], {"users": [{"user": "friend", "name": "合成朋友"}], "confirmed": True})

    def test_changing_the_target_drops_the_answers_and_confirming_it_keeps_them(self):
        resolve_targets(self.store, self.corpus)
        periods = PeriodStore(self.store, "attachment")
        periods.prepare("2026H1", 200, "rules")
        periods.save("2026H1", 1, 0, {"answer": 4, "proposed": 4, "confidence": "中", "why": "合成"}, [])
        save_target(self.store, self.corpus, "2026H1", ["lover"])
        self.assertEqual(periods.done("2026H1"), {(1, 0)})
        save_target(self.store, self.corpus, "2026H1", [])
        self.assertEqual(periods.done("2026H1"), set())

    def test_only_private_chats_and_real_periods_can_be_saved(self):
        for period, users in (("2026H3", []), ("2026H1", ["room"]), ("2026H1", ["nobody"]), ("2026H1", "lover"), ("2026H1", ["a"] * 6)):
            with self.assertRaises(SelfError):
                save_target(self.store, self.corpus, period, users)


class Sampling(unittest.TestCase):
    def relationship(self):
        rows = [line(index, "lover", f"没有等到回复让我心里没底 第 {index} 次", ms(2026, 2) + index * 86400000) for index in range(120)]
        rows += [line(1000 + index, "friend", f"我和对象吵架了 第 {index} 回", ms(2026, 2) + index * 86400000, "合成朋友") for index in range(30)]
        rows += [line(2000 + index, "friend", f"今天天气不错 {index}", ms(2026, 2) + index * 86400000, "合成朋友") for index in range(30)]
        rows += [line(3000 + index, "room", f"群里说对象 {index}", ms(2026, 2) + index * 86400000, "合成群") for index in range(30)]
        return Relationship("2026H1", rows, {"lover"}, {"room"})

    def test_lines_come_from_the_target_and_from_what_was_told_about_it(self):
        shown = sample(self.relationship(), 8, load_terms("interaction-terms.json")[8], 1)[0]
        users = {row["user"] for row, _ in shown}
        self.assertEqual(users, {"lover", "friend"})
        told = [row for row, note in shown if note]
        self.assertTrue(told and all(row["user"] == "friend" and "对象" in row["text"] for row in told))

    def test_a_type_named_outright_is_kept_out_of_the_lines(self):
        relationship = Relationship("2026H1", [line(1, "lover", "我是焦虑型依恋", ms(2026, 2)), line(2, "lover", "晚安", ms(2026, 2))], {"lover"}, set())
        self.assertEqual([row["text"] for row in relationship.inside.rows], ["晚安"])

    def test_passes_never_share_a_line(self):
        passes = sample(self.relationship(), 8, load_terms("interaction-terms.json")[8], 3)
        ids = [row["id"] for shown in passes for row, _ in shown]
        self.assertEqual(len(ids), len(set(ids)))

    def test_frequent_relationship_words_are_not_thrown_away_as_general_chat_noise(self):
        rows = [line(index, "lover", f"我担心你会离开我 第{index}次", ms(2026, 2) + index * 86400000) for index in range(120)]
        relationship = Relationship("2026H1", rows, {"lover"}, set())
        shown = sample(relationship, 8, {"yes": ["担心"], "no": ["放心"]}, 1)[0]
        self.assertGreater(len(shown), self_attachment.QUOTA_RANDOM)


class Answering(unittest.TestCase):
    def setUp(self):
        self.store = fresh_store(self)
        self.corpus = Corpus(chat("lover", 200, 30, ms(2026, 2)) + chat("friend", 300, 2, ms(2025, 9), "合成朋友"), CHATS)
        self.plugin = SimpleNamespace(models=Models())

    def run_job(self, depth="deep"):
        before = len(self.plugin.models.requests)
        AttachmentAnswers(self.plugin, self.store, "synthetic", self.corpus, depth).work(
            SimpleNamespace(check=lambda: None, cancelled=threading.Event()))
        return len(self.plugin.models.requests) - before

    def test_a_period_without_a_target_costs_nothing_and_answers_are_kept(self):
        self.assertEqual(self.run_job(), 24)
        for request in self.plugin.models.requests:
            self.assertEqual(request['system'], self_attachment.SYSTEM)
            self.assertTrue(request['prompt'].endswith(OUTPUT_FORMAT_NOTE.format(field='why')))
        self.assertEqual(self.run_job(), 0)

    def test_the_view_scores_the_period_and_names_its_target(self):
        self.run_job()
        view = attachment_view(self.store)
        self.assertEqual([period["id"] for period in view["periods"]], ["2025H2", "2026H1"])
        self.assertEqual(view["periods"][0]["status"], "no-target")
        period = view["periods"][1]
        self.assertEqual(period["target"], {"users": ["lover"], "names": ["合成对象"], "confirmed": False})
        self.assertEqual(period["factors"]["att_anx"]["score"], 4)
        self.assertEqual(period["factors"]["att_avo"]["score"], 2.5)
        self.assertEqual(period["letters"], ["焦虑"])
        detail = attachment_detail(self.store, "2026H1", "att_anx")
        self.assertEqual([item["item"] for item in detail["items"]], [5, 6, 7, 8])
        self.assertTrue(all(item["inner"] for item in detail["items"]))

    def test_a_type_or_score_edit_shows_and_the_model_stays_on_record(self):
        self.run_job()
        save_attachment_edit(self.store, "2026H1", "type", "安全")
        save_attachment_edit(self.store, "2026H1", "score:att_anx", 2.5)
        period = next(row for row in attachment_view(self.store)["periods"] if row["id"] == "2026H1")
        self.assertEqual(period["letters"], ["安全"])
        self.assertEqual(period["factors"]["att_anx"]["score"], 2.5)
        self.assertEqual((period["ai"]["type"], period["ai"]["score:att_anx"]), ("焦虑", 4))
        self.assertEqual(period["edited"], ["score:att_anx", "type"])

    def test_a_half_year_without_a_relationship_can_still_be_named(self):
        self.run_job()
        save_attachment_edit(self.store, "2025H2", "type", "回避")
        period = next(period for period in attachment_view(self.store)["periods"] if period["id"] == "2025H2")
        self.assertEqual((period["letters"], period["ai"]["type"]), (["回避"], ""))

    def test_another_target_drops_the_edits_of_the_last_relationship(self):
        self.run_job("basic")
        save_attachment_edit(self.store, "2026H1", "type", "安全")
        save_target(self.store, self.corpus, "2026H1", ["lover"])
        self.assertEqual(self.store.meta("attachmentEdits"), {"2026H1": {"type": "安全"}})
        save_target(self.store, self.corpus, "2026H1", ["friend"])
        self.assertEqual(self.store.meta("attachmentEdits"), {})

    def test_the_models_pick_stays_visible_after_the_user_changes_it(self):
        resolve_targets(self.store, self.corpus)
        save_target(self.store, self.corpus, "2026H1", ["friend"])
        self.assertEqual(target_choices(self.corpus, "2026H1")["proposed"], [{"user": "lover", "name": "合成对象"}])

    def test_only_the_four_types_are_saved(self):
        for field, value in (("type", "INFJ"), ("type", "焦虑/安全"), ("report", "安全"), ("score:big5_e", 3)):
            with self.assertRaises(SelfError):
                save_attachment_edit(self.store, "2026H1", field, value)

    def test_a_new_target_asks_that_period_again(self):
        self.run_job("basic")
        save_target(self.store, self.corpus, "2026H1", ["friend"])
        self.corpus.lines += chat("friend", 150, 0, ms(2026, 3), "合成朋友")
        self.assertEqual(self.run_job("basic"), 8)

    def test_only_a_shift_within_one_relationship_is_a_change(self):
        rows = lambda period, value, spread: [{"item": item, "pass": number, "answer": value + (number - 1) * spread}
                                              for item in (5, 6, 7, 8) for number in range(3)]
        periods = PeriodStore(self.store, "attachment")
        for period, value, users in (("2025H2", 2, ["lover"]), ("2026H1", 4, ["friend"])):
            periods.prepare(period, 100, "rules")
            for row in rows(period, value, 0):
                periods.save(period, row["item"], row["pass"], {"answer": row["answer"], "proposed": row["answer"], "confidence": "中", "why": ""},
                             [{"k": "自述", "user": "lover"}])
        self.store_targets({"2025H2": ["lover"], "2026H1": ["friend"]})
        self.assertEqual(attachment_view(self.store)["changes"], [])
        self.store_targets({"2025H2": ["lover"], "2026H1": ["lover"]})
        self.assertEqual([change["key"] for change in attachment_view(self.store)["changes"]], ["att_anx"])

    def store_targets(self, targets):
        with self.store.lock, self.store.db:
            self.store._meta("attachmentTargets", {period: {"users": [{"user": user, "name": user} for user in users], "confirmed": True}
                                                   for period, users in targets.items()})


if __name__ == "__main__":
    unittest.main()
