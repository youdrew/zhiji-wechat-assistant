"""Synthetic message subscriptions and quiet scheduling; no clocks, models or WeChat access."""
import copy
import unittest
from types import SimpleNamespace
from unittest import mock

import scheme


class FakeTimer:
    def __init__(self, delay, callback, args):
        self.delay, self.callback, self.args = delay, callback, args
        self.daemon = False
        self.started = False
        self.cancelled = False

    def start(self):
        self.started = True

    def cancel(self):
        self.cancelled = True

    def fire(self, *, even_if_cancelled=False):
        if even_if_cancelled or not self.cancelled:
            self.callback(*self.args)


class Timers:
    def __init__(self):
        self.items = []

    def __call__(self, delay, callback, args):
        timer = FakeTimer(delay, callback, args)
        self.items.append(timer)
        return timer


class AutoUpdateEventTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = {"values": {"autoUpdate": True}, "revision": 0}
        self.core = SimpleNamespace(get=mock.Mock(side_effect=lambda _path: copy.deepcopy(self.snapshot)),
                                    subscribe=mock.Mock())
        self.plugin = SimpleNamespace(core=self.core)
        self.accounts = mock.Mock()
        self.analysis = mock.Mock()
        self.analysis.status.return_value = {"analyzed": True}
        self.analysis.active.return_value = False
        self.start = mock.Mock()
        self.timers = Timers()
        self.events = scheme.AutoUpdateEvents(self.plugin, self.analysis, self.accounts, self.start, self.timers)
        self.addCleanup(self.events.close)

    def message(self, user="friend"):
        self.events.message({"account": "account", "user": user, "messages": []})

    def test_unanalyzed_friend_never_subscribes_schedules_or_starts(self):
        self.analysis.status.return_value = {"analyzed": False}
        with mock.patch.object(scheme, "auto_update") as update:
            self.assertFalse(self.events.ensure_subscription("account", "friend"))
            self.message()
            self.assertEqual(self.timers.items, [])
            update.assert_not_called()
        self.core.subscribe.assert_not_called()
        self.start.assert_not_called()

    def test_success_and_open_repair_subscription_once_without_history_replay(self):
        self.assertTrue(self.events.finished("account", "friend") is None)
        self.events.ensure_subscription("account", "friend")
        self.core.subscribe.assert_called_once_with("account", "friend", replay_live=False)
        self.assertEqual(self.timers.items, [])

    def test_continuous_messages_restart_one_quiet_timer(self):
        with mock.patch.object(scheme, "auto_update", return_value=False) as update:
            self.message()
            self.message()
            self.assertEqual(len(self.timers.items), 2)
            first, latest = self.timers.items
            self.assertTrue(first.cancelled)
            self.assertEqual(latest.delay, scheme.QUIET_SECONDS)
            update.assert_not_called()
            latest.fire()
            update.assert_called_once_with(self.plugin, self.analysis, self.accounts, "account", "friend", self.start)

    def test_running_friend_defers_one_followup_until_task_finishes(self):
        self.analysis.active.return_value = True
        self.message()
        self.message()
        self.assertEqual(self.timers.items, [])
        self.assertEqual(self.events.pending, {("account", "friend")})
        self.analysis.active.return_value = False
        with mock.patch.object(scheme, "auto_update", return_value=False) as update:
            self.events.finished("account", "friend")
            self.events.finished("account", "friend")
            self.assertEqual(len(self.timers.items), 1)
            self.assertEqual(self.timers.items[0].delay, 0.0)
            self.timers.items[0].fire()
            update.assert_called_once()

    def test_a_task_starting_during_fire_keeps_one_followup(self):
        self.message()

        def starts_competing_task(*_args):
            self.analysis.active.return_value = True
            return False

        with mock.patch.object(scheme, "auto_update", side_effect=starts_competing_task):
            self.timers.items[0].fire()
        self.assertEqual(self.events.pending, {("account", "friend")})
        self.analysis.active.return_value = False
        self.events.finished("account", "friend")
        self.assertEqual(len(self.timers.items), 2)
        self.assertEqual(self.timers.items[1].delay, 0.0)

    def test_disabled_setting_blocks_new_work_and_an_already_due_timer(self):
        self.message()
        self.snapshot["values"]["autoUpdate"] = False
        with mock.patch.object(scheme, "auto_update") as update:
            self.message("another-friend")
            self.assertFalse(self.events.ensure_subscription("account", "friend"))
            self.timers.items[0].fire()
            update.assert_not_called()
        self.assertEqual(len(self.timers.items), 1)
        self.core.subscribe.assert_not_called()
        self.assertGreaterEqual(self.core.get.call_count, 4)

    def test_close_cancels_every_timer_and_blocks_late_callbacks(self):
        self.message()
        self.message("another-friend")
        timers = list(self.timers.items)
        self.events.close()
        self.assertTrue(all(timer.cancelled for timer in timers))
        with mock.patch.object(scheme, "auto_update") as update:
            for timer in timers:
                timer.fire(even_if_cancelled=True)
            self.message()
            update.assert_not_called()
        self.assertEqual(len(self.timers.items), 2)

    def test_failed_update_does_not_schedule_a_tight_retry(self):
        with mock.patch.object(scheme, "auto_update", return_value=False):
            self.message()
            self.timers.items[0].fire()
        self.assertEqual(self.events.timers, {})
        self.assertEqual(len(self.timers.items), 1)


if __name__ == "__main__":
    unittest.main()
