"""Quiet, account-local scheduling for the existing unified incremental analysis."""

import threading
import time

from kyf_plugin import CoreError
from kyf_plugin.settings import read_settings
from self_contracts import SelfError

AUTO_ELIGIBLE = "selfAnalysisAutoEligible"
PERIOD_SECONDS = 15 * 60.0
MESSAGE_QUIET_SECONDS = 2 * 60.0
BUSY_SECONDS = 60.0
FAILURE_BACKOFF = (60.0, 300.0, 900.0)


def mark_completed(store):
    with store.lock, store.db:
        store._meta(AUTO_ELIGIBLE, True)


class AutoUpdate:
    def __init__(self, service, timer_factory=threading.Timer, clock=time.monotonic):
        self.service = service
        self.timer_factory = timer_factory
        self.clock = clock
        self.lock = threading.RLock()
        self.timers = {}
        self.generations = {}
        self.refresh_history = {}
        self.states = {}
        self.closed = False

    def _enabled(self):
        try:
            return read_settings(self.service.plugin.core, {"autoUpdate": bool})["values"]["autoUpdate"]
        except CoreError:
            return False

    def _eligible(self, store):
        if store.meta(AUTO_ELIGIBLE, False):
            return True
        saved = store.meta("selfAnalysisRun", {})
        if saved.get("state") != "done":
            return False
        mark_completed(store)
        return True

    def _state(self, account):
        return self.states.setdefault(account, {"dirty": False, "lastMessage": None, "failures": 0})

    def _cancel_locked(self, account):
        self.generations[account] = self.generations.get(account, 0) + 1
        timer = self.timers.pop(account, None)
        if timer is not None:
            timer.cancel()

    def _schedule_locked(self, account, delay, refresh_history=None):
        self._cancel_locked(account)
        if refresh_history is not None:
            self.refresh_history[account] = refresh_history
        self.refresh_history.setdefault(account, False)
        generation = self.generations[account]
        timer = self.timer_factory(delay, self._fire, args=(account, generation))
        timer.daemon = True
        self.timers[account] = timer
        timer.start()

    def _quiet_delay(self, state):
        if state["lastMessage"] is None:
            return MESSAGE_QUIET_SECONDS
        return max(0.0, state["lastMessage"] + MESSAGE_QUIET_SECONDS - self.clock())

    def restore(self, account):
        if not self._enabled():
            return False
        store, _ = self.service._account(account)
        if not self._eligible(store):
            return False
        with self.lock:
            if self.closed:
                return False
            if account not in self.timers:
                self._schedule_locked(account, BUSY_SECONDS if self.service._auto_busy(account) else PERIOD_SECONDS,
                                      refresh_history=True)
        return True

    def changed(self, account):
        if not self._enabled():
            return
        store, _ = self.service._account(account)
        if not self._eligible(store):
            return
        with self.lock:
            if self.closed:
                return
            state = self._state(account)
            state.update(dirty=True, lastMessage=self.clock())
            if self.service._auto_busy(account):
                if account not in self.timers:
                    self._schedule_locked(account, BUSY_SECONDS, refresh_history=False)
            else:
                self._schedule_locked(account, self._quiet_delay(state), refresh_history=False)

    def updated(self, account, view):
        if view.get("state") == "running" or not self._enabled():
            return
        store, _ = self.service._account(account)
        if not self._eligible(store):
            return
        with self.lock:
            if self.closed:
                return
            state = self._state(account)
            periodic = None
            if view.get("state") == "done":
                state["failures"] = 0
                delay = self._quiet_delay(state) if state["dirty"] else PERIOD_SECONDS
                periodic = not state["dirty"]
                state["dirty"] = False
            elif state["dirty"]:
                delay, periodic = self._quiet_delay(state), False
                state["dirty"] = False
            elif view.get("state") in ("paused", "cancelled", "interrupted"):
                delay, periodic = PERIOD_SECONDS, True
            else:
                state["failures"] += 1
                delay = FAILURE_BACKOFF[min(state["failures"] - 1, len(FAILURE_BACKOFF) - 1)]
            self._schedule_locked(account, delay, refresh_history=periodic)

    def _failed(self, account):
        if not self._enabled():
            return
        with self.lock:
            if self.closed:
                return
            state = self._state(account)
            state["failures"] += 1
            delay = FAILURE_BACKOFF[min(state["failures"] - 1, len(FAILURE_BACKOFF) - 1)]
            self._schedule_locked(account, delay)

    def _fire(self, account, generation):
        with self.lock:
            if self.closed or self.generations.get(account) != generation:
                return
            self.timers.pop(account, None)
            self.generations.pop(account, None)
            refresh_history = self.refresh_history.get(account, False)
        if not self._enabled():
            return
        try:
            store, _ = self.service._account(account)
            if not self._eligible(store):
                return
        except Exception:
            self._failed(account)
            return
        if self.service._auto_busy(account):
            if self._enabled():
                with self.lock:
                    if not self.closed:
                        self._schedule_locked(account, BUSY_SECONDS)
            return
        with self.lock:
            self._state(account)["dirty"] = False
        try:
            result = self.service.analyze(account, {"refreshHistory": refresh_history}, remember=False)
        except SelfError as exc:
            if exc.code == "analysis-busy":
                if self._enabled():
                    with self.lock:
                        if not self.closed:
                            self._schedule_locked(account, BUSY_SECONDS)
            else:
                self._failed(account)
        except Exception:
            self._failed(account)
        else:
            if isinstance(result, dict) and result.get("state") == "done":
                with self.lock:
                    scheduled = account in self.timers
                if not scheduled:
                    self.updated(account, result)

    def close(self):
        with self.lock:
            if self.closed:
                return
            self.closed = True
            for timer in self.timers.values():
                timer.cancel()
            self.timers.clear()
            self.generations.clear()
            self.refresh_history.clear()
            self.states.clear()
