"""Deterministic task routing and real tool-prefetch calls on synthetic data."""
import unittest
from unittest import mock

from self_task_router import latest_friend_text, prefetch, state_text, task_route


class TaskRouterTests(unittest.TestCase):
    def test_latest_friend_text_and_fixed_routes(self):
        cases = [
            ("最近在干嘛", "recent"),
            ("我们上次见面是什么时候", "relationship"),
            ("你喜欢吃什么", "profile"),
            ("你一般怎么安慰别人", "replies"),
            ("随便聊聊", "conversation"),
        ]
        for text, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(task_route([{"from": "friend", "text": text}])["kind"], expected)
        self.assertEqual(latest_friend_text([{"from": "me", "text": "后来"}, {"from": "friend", "text": "在吗"}]), "在吗")

    def test_replies_use_global_scope_only_for_general_questions(self):
        general = task_route([{"from": "friend", "text": "你一般怎么安慰别人"}])
        specific = task_route([{"from": "friend", "text": "这句话怎么回"}])
        self.assertEqual(general["scope"], "global")
        self.assertEqual(specific["scope"], "inherit")

    def test_ambiguous_short_message_enters_clarification_without_tools(self):
        route = task_route([{"from": "friend", "text": "这个怎么样"}])
        tools = mock.Mock()
        self.assertEqual(prefetch(tools, route)["kind"], "clarify")
        tools.call.assert_not_called()
        self.assertIn("澄清", state_text(route, "fallback"))

    def test_prefetch_calls_the_real_selected_tool(self):
        tools = mock.Mock()
        tools.call.return_value = ('{"replies":[]}', False)
        route = prefetch(tools, task_route([{"from": "friend", "text": "你一般怎么安慰别人"}]))
        tools.call.assert_called_once_with("search_my_replies",
                                           {"query": "你一般怎么安慰别人", "scope": "global", "limit": 4})
        self.assertIn('"replies"', state_text(route, "fallback"))


if __name__ == "__main__":
    unittest.main()
