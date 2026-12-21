"""The default scheme's task and automatic-update rules, shared by the plugin entry and its tests.

Copyright 2026 Know Your Friends contributors. SPDX-License-Identifier: Apache-2.0"""
from __future__ import annotations

import threading

from analysis_store import FriendStore
from contracts import AdvisorError
from kyf_plugin import CoreError
from kyf_plugin.settings import read_settings

SCHEME = "default"
QUIET_SECONDS = 60.0


class AutoUpdateEvents:
    """Subscriptions and quiet timers for small background updates of already analysed friends."""

    def __init__(self, plugin, analysis, accounts, start, timer_factory=threading.Timer):
        self.plugin, self.analysis, self.accounts, self.start = plugin, analysis, accounts, start
        self.timer_factory = timer_factory
        self.lock = threading.RLock()
        self.timers = {}
        self.generations = {}
        self.pending = set()
        self.subscriptions = set()
        self.closed = False

    @staticmethod
    def _key(account, user):
        return (account, user) if isinstance(account, str) and account and isinstance(user, str) and user \
            and not user.endswith("@chatroom") else None

    def _enabled(self):
        try:
            return read_settings(self.plugin.core, {"autoUpdate": bool})["values"]["autoUpdate"]
        except CoreError:
            return False

    def _cancel_locked(self, key):
        self.generations[key] = self.generations.get(key, 0) + 1
        timer = self.timers.pop(key, None)
        if timer is not None:
            timer.cancel()

    def _schedule_locked(self, key, delay):
        self._cancel_locked(key)
        generation = self.generations[key]
        timer = self.timer_factory(delay, self._fire, args=(*key, generation))
        timer.daemon = True
        self.timers[key] = timer
        timer.start()

    def ensure_subscription(self, account, user):
        key = self._key(account, user)
        if key is None or not self._enabled():
            return False
        with self.lock:
            if self.closed or key in self.subscriptions:
                return False
        try:
            database = self.accounts.account(account)
            if not self.analysis.status(account, user, FriendStore(database))["analyzed"]:
                return False
            self.plugin.core.subscribe(account, user, replay_live=False)
        except (AdvisorError, CoreError):
            return False
        with self.lock:
            if self.closed:
                return False
            self.subscriptions.add(key)
        return True

    def message(self, event):
        key = self._key(event.get("account"), event.get("user"))
        if key is None or not self._enabled():
            return
        account, user = key
        try:
            database = self.accounts.account(account)
            if not self.analysis.status(account, user, FriendStore(database))["analyzed"]:
                return
        except (AdvisorError, CoreError):
            return
        with self.lock:
            if self.closed:
                return
            if self.analysis.active(account, user):
                self._cancel_locked(key)
                self.pending.add(key)
                return
            self._schedule_locked(key, QUIET_SECONDS)

    def finished(self, account, user):
        self.ensure_subscription(account, user)
        key = self._key(account, user)
        if key is None:
            return
        if not self._enabled():
            with self.lock:
                self.pending.discard(key)
            return
        with self.lock:
            if self.closed or self.analysis.active(account, user):
                return
            if key not in self.pending:
                return
            self.pending.remove(key)
            self._schedule_locked(key, 0.0)

    def _fire(self, account, user, generation):
        key = (account, user)
        with self.lock:
            if self.closed or self.generations.get(key) != generation:
                return
            self.timers.pop(key, None)
            self.generations.pop(key, None)
        if not self._enabled():
            return
        if self.analysis.active(account, user):
            with self.lock:
                if not self.closed:
                    self.pending.add(key)
            return
        try:
            started = auto_update(self.plugin, self.analysis, self.accounts, account, user, self.start)
        except (AdvisorError, CoreError):
            started = False
        if not started and self.analysis.active(account, user):
            with self.lock:
                if not self.closed:
                    self.pending.add(key)

    def close(self):
        with self.lock:
            if self.closed:
                return
            self.closed = True
            for timer in self.timers.values():
                timer.cancel()
            self.timers.clear()
            self.generations.clear()
            self.pending.clear()
            self.subscriptions.clear()


def run_scheme(analysis, accounts, task):
    """Run one Core scheme task to its end and report the final state to Core."""
    try:
        state = analysis.run_task(task)
    except AdvisorError as exc:
        task.finish("failed", {"code": exc.code, "message": exc.message})
        return
    run = analysis.status(task.account, task.user, FriendStore(accounts.account(task.account)))["run"] or {}
    if state in ("done", "partial"):
        task.finish(state)
    elif not task.cancelled.is_set():
        task.finish("failed", {"code": run.get("state") or "failed",
                               "message": run.get("error") or ("已中断，可继续" if run.get("state") == "interrupted"
                                                               else "分析未完成")})


def auto_update(plugin, analysis, accounts, account, user, start):
    """An analysed friend whose window opened, or whose human data changed: update when it is small."""
    if not account or not user or user.endswith("@chatroom"):
        return False
    if not read_settings(plugin.core, {"autoUpdate": bool})["values"]["autoUpdate"]:
        return False
    try:
        database = accounts.account(account)
        database.forget_human(user)
        database.sync(user)
        if not analysis.maybe_auto(account, user, FriendStore(database)):
            return False
        created = plugin.core.post("tasks", {"kind": "scheme", "scheme": SCHEME, "account": account, "user": user,
                                             "title": "知己分析 · 自动更新",
                                             "params": {"mode": "update", "trigger": "auto"}})
    except (AdvisorError, CoreError):
        return False
    start(created["task"], created["execution"])
    return True
