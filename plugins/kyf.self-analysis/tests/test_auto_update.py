"""Deterministic unified-analysis scheduling with no real clock, Core, model or chat."""
import copy
import unittest
from contextlib import nullcontext
from types import SimpleNamespace
from unittest import mock

from self_auto_update import (AUTO_ELIGIBLE, BUSY_SECONDS, FAILURE_BACKOFF, MESSAGE_QUIET_SECONDS,
                              PERIOD_SECONDS, AutoUpdate)
from self_contracts import SelfError


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class FakeTimer:
    def __init__(self, delay, callback, args):
        self.delay, self.callback, self.args = delay, callback, args
        self.daemon = False
        self.cancelled = False

    def start(self):
        pass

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


class Store:
    def __init__(self, state="done"):
        self.values = {"selfAnalysisRun": {"state": state}}
        self.lock, self.db = nullcontext(), nullcontext()

    def meta(self, key, default=None):
        return copy.deepcopy(self.values.get(key, default))

    def _meta(self, key, value):
        self.values[key] = copy.deepcopy(value)


class AutoUpdateTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = {"values": {"autoUpdate": True}, "revision": 0}
        self.store = Store()
        self.service = SimpleNamespace(plugin=SimpleNamespace(core=SimpleNamespace(
            get=mock.Mock(side_effect=lambda _path: copy.deepcopy(self.snapshot)))),
            _account=mock.Mock(return_value=(self.store, None)), _auto_busy=mock.Mock(return_value=False),
            analyze=mock.Mock(return_value={"state": "running"}))
        self.clock = Clock()
        self.timers = Timers()
        self.auto = AutoUpdate(self.service, self.timers, self.clock)
        self.addCleanup(self.auto.close)

    def test_first_unfinished_analysis_never_starts_automatically(self):
        self.store.values["selfAnalysisRun"]["state"] = "partial"
        self.assertFalse(self.auto.restore("account"))
        self.auto.changed("account")
        self.assertEqual(self.timers.items, [])
        self.service.analyze.assert_not_called()
        self.assertNotIn(AUTO_ELIGIBLE, self.store.values)

    def test_completed_analysis_restores_one_period_and_persistent_eligibility(self):
        self.assertTrue(self.auto.restore("account"))
        self.auto.restore("account")
        self.assertEqual(len(self.timers.items), 1)
        self.assertEqual(self.timers.items[0].delay, PERIOD_SECONDS)
        self.assertTrue(self.store.values[AUTO_ELIGIBLE])
        self.store.values["selfAnalysisRun"]["state"] = "partial"
        self.auto.updated("account", {"state": "done"})
        self.assertEqual(len(self.timers.items), 2)
        self.assertEqual(self.timers.items[-1].delay, PERIOD_SECONDS)

    def test_continuous_messages_use_one_short_quiet_timer(self):
        self.auto.changed("account")
        self.clock.now += 20
        self.auto.changed("account")
        self.assertEqual(len(self.timers.items), 2)
        self.assertTrue(self.timers.items[0].cancelled)
        self.assertEqual(self.timers.items[1].delay, MESSAGE_QUIET_SECONDS)
        self.service.analyze.assert_not_called()
        self.timers.items[1].fire()
        self.service.analyze.assert_called_once_with("account", {"refreshHistory": False}, remember=False)

    def test_busy_account_defers_without_duplicate_tasks(self):
        self.service._auto_busy.return_value = True
        self.auto.changed("account")
        self.auto.changed("account")
        self.assertEqual(len(self.timers.items), 1)
        self.assertEqual(self.timers.items[0].delay, BUSY_SECONDS)
        self.timers.items[0].fire()
        self.service.analyze.assert_not_called()
        self.service._auto_busy.return_value = False
        self.timers.items[1].fire()
        self.service.analyze.assert_called_once()

    def test_message_end_rechecks_dirty_work_and_period_needs_no_event(self):
        self.service._auto_busy.return_value = True
        self.auto.changed("account")
        self.clock.now += MESSAGE_QUIET_SECONDS + 1
        self.service._auto_busy.return_value = False
        self.auto.updated("account", {"state": "done"})
        self.assertEqual(self.timers.items[-1].delay, 0.0)
        self.timers.items[-1].fire()
        self.service.analyze.assert_called_once()
        self.auto.updated("account", {"state": "done"})
        periodic = self.timers.items[-1]
        self.assertEqual(periodic.delay, PERIOD_SECONDS)
        self.service.analyze.return_value = {"state": "done"}
        periodic.fire()
        self.assertEqual(self.service.analyze.call_count, 2)
        self.service.analyze.assert_called_with("account", {"refreshHistory": True}, remember=False)
        self.assertEqual(self.timers.items[-1].delay, PERIOD_SECONDS)

    def test_disabled_setting_blocks_restore_events_and_due_timers(self):
        self.snapshot["values"]["autoUpdate"] = False
        self.assertFalse(self.auto.restore("account"))
        self.auto.changed("account")
        self.assertEqual(self.timers.items, [])
        self.snapshot["values"]["autoUpdate"] = True
        self.auto.changed("account")
        self.snapshot["values"]["autoUpdate"] = False
        self.timers.items[0].fire()
        self.service.analyze.assert_not_called()

    def test_failures_back_off_and_are_capped(self):
        self.auto.restore("account")
        self.service.analyze.side_effect = SelfError("synthetic-failure", "合成失败")
        delays = []
        for index in range(4):
            self.timers.items[-1].fire()
            delays.append(self.timers.items[-1].delay)
        self.assertEqual(delays, [*FAILURE_BACKOFF, FAILURE_BACKOFF[-1]])
        self.service.analyze.assert_called_with("account", {"refreshHistory": True}, remember=False)

    def test_close_cancels_every_timer_and_blocks_late_work(self):
        other = Store()
        self.service._account.side_effect = lambda account: (other if account == "other" else self.store, None)
        self.auto.changed("account")
        self.auto.changed("other")
        timers = list(self.timers.items)
        self.auto.close()
        self.assertTrue(all(timer.cancelled for timer in timers))
        for timer in timers:
            timer.fire(even_if_cancelled=True)
        self.auto.changed("account")
        self.service.analyze.assert_not_called()
        self.assertEqual(len(self.timers.items), 2)


if __name__ == "__main__":
    unittest.main()
