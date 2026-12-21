"""DeepSeek Harness (DSH) for the reply agent: installation, launch patch, ACP session and a loopback model relay.

Copyright 2026 Know Your Friends contributors. SPDX-License-Identifier: Apache-2.0"""
from __future__ import annotations

import hmac
import json
import os
import secrets
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HARNESS_NAME = "DeepSeek Harness"
CLI_ENTRY = ("dsh", "node_modules", "@deepseek-ai", "dsh-desktop-host", "lib", "cli.js")
PROVIDER = "zhiji"
SECRET_ENV = "ZHIJI_RELAY_SECRET"
CONTROL_TIMEOUT = 30.0
THINKING = ("low", "medium", "high")
HARNESS_APIS = {"chat_completions": "openai-completions", "ollama": "openai-completions", "anthropic": "anthropic-messages"}
ANTHROPIC_HEADERS = ("anthropic-version", "anthropic-beta")
DISABLED_ROWS = ("tool-plugin-manager", "plugin-manager", "tool-working-directory", "tool-bash", "tool-pwsh", "tool-jobs", "jobs",
                 "tool-fs-search", "agent-instructions", "skill-filesystem", "tool-skill", "commands", "command-feedback", "goal",
                 "goal-round-driver", "command-goal", "plan-mode", "command-compact", "subagent", "subagent-spawn-in-process",
                 "subagent-fork-in-process", "tool-subagent-control", "tool-subagent", "tool-subagent-fork", "ptc-runtime",
                 "workflow-ptc", "tool-workflow", "tool-todo", "tool-goal", "web", "web-search-deepseek", "web-deepseek-api",
                 "web-fetch-http", "tool-web", "tool-result-pruner", "remote-access", "deepseek-account", "llm-deepseek",
                 "llm-deepseek-account", "session-log-deepseek", "session-title-llm", "otel", "session-telemetry-otel",
                 "mcp-resources", "tool-fs")


class EngineError(RuntimeError):
    def __init__(self, code, detail=""):
        super().__init__(code)
        self.code, self.detail = code, detail


def known_folders():
    """Program folders from the shell: Core starts plugins without LOCALAPPDATA/ProgramFiles (see kyf.advisor)."""
    if sys.platform != "win32":
        return {}
    import ctypes
    from ctypes import wintypes

    class Guid(ctypes.Structure):
        _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]

    def folder(a, b, c, d):
        pointer = ctypes.c_wchar_p()
        try:
            shell32, ole32 = ctypes.WinDLL("shell32"), ctypes.WinDLL("ole32")
            shell32.SHGetKnownFolderPath.argtypes = [ctypes.POINTER(Guid), wintypes.DWORD, wintypes.HANDLE,
                                                     ctypes.POINTER(ctypes.c_wchar_p)]
            ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
            if shell32.SHGetKnownFolderPath(ctypes.byref(Guid(a, b, c, (ctypes.c_ubyte * 8)(*d))), 0, None,
                                            ctypes.byref(pointer)) != 0:
                return None
            value = pointer.value
            ole32.CoTaskMemFree(ctypes.cast(pointer, ctypes.c_void_p))
            return value
        except (OSError, AttributeError):
            return None

    found = {"LOCALAPPDATA": folder(0xF1B32785, 0x6FBA, 0x4FCF, (0x9D, 0x55, 0x7B, 0x8E, 0x7F, 0x15, 0x70, 0x91)),
             "ProgramFiles": folder(0x905E63B6, 0xC1BF, 0x494E, (0xB2, 0x9C, 0x65, 0xB7, 0x32, 0xD3, 0xD2, 0x1A))}
    return {name: value for name, value in found.items() if value}


def harness_install(root=None, environ=None):
    """``(executable, cli)`` of the first DSH installation found, or None (Windows desktop layout)."""
    environ = {**known_folders(), **os.environ} if environ is None else environ
    folders = []
    if environ.get("KYF_DSH_INSTALL"):
        folders.append(Path(environ["KYF_DSH_INSTALL"]))
    if root is not None:
        folders.append(Path(root) / "runtime" / "dsh")
    for name, rest in (("LOCALAPPDATA", ("Programs", HARNESS_NAME)), ("ProgramFiles", (HARNESS_NAME,))):
        if environ.get(name):
            folders.append(Path(environ[name], *rest))
    for folder in folders:
        executable, archive = folder / (HARNESS_NAME + ".exe"), folder / "resources" / "app.asar"
        if executable.is_file() and archive.is_file():
            return executable, archive.joinpath(*CLI_ENTRY)
    return None


def patch_text(entries):
    """DSH reads the launch patch as JSON; non-ASCII stays literal except separators that break line readers."""
    return json.dumps(entries, ensure_ascii=False, indent=1).replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def launch_patch(model, base_url, persona, workspace, context_tokens=131072, output_tokens=8192, protocol="chat_completions"):
    if protocol not in HARNESS_APIS:
        raise EngineError("engine-protocol")
    return patch_text([
        {"id": "llm-pi-ai", "config": {"providers": {PROVIDER: {
            "displayName": "知己自动回复模型中转", "api": HARNESS_APIS[protocol], "baseURL": base_url, "apiKeyEnv": SECRET_ENV,
            "models": [{"id": model, "name": model, "contextWindow": context_tokens, "maxTokens": output_tokens}]}}}},
        {"id": "acp", "config": {"provider": PROVIDER, "model": model}},
        {"id": "agent-default-model", "config": {"provider": PROVIDER, "model": model}},
        {"id": "system-prompt", "config": {"personaPrefix": persona.replace("{{", "{ {")}},
        *({"id": row, "disabled": True} for row in DISABLED_ROWS),
        {"id": "sandbox-policy", "config": {"mode": "read-only", "workspaceRoot": str(workspace)}},
        {"id": "compaction-basic", "config": {"thresholdRatio": 0.92, "headroomTokens": 512}},
    ])


def harness_environment(home, agents_home, secret):
    """System basics, its own DSH_HOME and an empty shared-agents home, telemetry off, and the relay secret only."""
    env = {name: os.environ[name] for name in ("SystemRoot", "SYSTEMROOT", "WINDIR", "SystemDrive", "ComSpec", "COMSPEC",
                                               "PATHEXT", "PROCESSOR_ARCHITECTURE", "PROCESSOR_IDENTIFIER",
                                               "NUMBER_OF_PROCESSORS", "TEMP", "TMP", "LANG", "LC_ALL") if os.environ.get(name)}
    system_root = os.environ.get("SystemRoot") or os.environ.get("WINDIR")
    home = str(home)
    env.update(PATH=str(Path(system_root) / "System32") if system_root else os.environ.get("PATH", ""),
               HOME=home, USERPROFILE=home, APPDATA=str(Path(home) / "AppData" / "Roaming"),
               LOCALAPPDATA=str(Path(home) / "AppData" / "Local"), ELECTRON_RUN_AS_NODE="1", ELECTRON_NO_ATTACH_CONSOLE="1",
               DSH_HOME=home, DSH_AGENTS_HOME=str(agents_home), DSH_TELEMETRY_MODE="OFF", DO_NOT_TRACK="1",
               OTEL_SDK_DISABLED="true", NO_COLOR="1", **{SECRET_ENV: secret})
    return env


def attach_images(body, images, protocol="chat_completions"):
    """Add ``images`` (``{mime, data}``) to the first user message of a chat-completions or Anthropic body, once."""
    anthropic = protocol == "anthropic"
    kind = "image" if anthropic else "image_url"
    for message in body.get("messages") or []:
        if message.get("role") != "user":
            continue
        content = message.get("content")
        parts = [{"type": "text", "text": content}] if isinstance(content, str) else list(content or [])
        if any(isinstance(part, dict) and part.get("type") == kind for part in parts):
            return
        parts += [({"type": "image", "source": {"type": "base64", "media_type": image["mime"], "data": image["data"]}}
                   if anthropic else {"type": "image_url", "image_url": {"url": f"data:{image['mime']};base64,{image['data']}"}})
                  for image in images]
        message["content"] = parts
        return


class ModelRelay:
    """Loopback OpenAI-compatible relay for one DSH process."""

    def __init__(self, upstream, thinking="medium", protocol="chat_completions"):
        if thinking not in THINKING:
            raise ValueError("thinking")
        if protocol not in HARNESS_APIS:
            raise ValueError("protocol")
        self.upstream, self.thinking, self.protocol = upstream, thinking, protocol
        self.images = []
        self.secret = secrets.token_urlsafe(32)
        self.calls, self.lock = [], threading.Lock()
        owner = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def handle_one_request(self):
                try:
                    super().handle_one_request()
                except (ConnectionError, OSError):
                    self.close_connection = True

            def do_POST(self):
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if 0 < length <= 64 * 1024 * 1024 else b""
                bearer = hmac.compare_digest(self.headers.get("Authorization", "").encode(), ("Bearer " + owner.secret).encode())
                api_key = hmac.compare_digest(self.headers.get("x-api-key", "").encode(), owner.secret.encode())
                if not (bearer or api_key):
                    self.send_response(401)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                body = json.loads(raw or b"{}")
                owner._forward(self, self.path, body, {name: self.headers[name] for name in ANTHROPIC_HEADERS
                                                       if owner.protocol == "anthropic" and self.headers.get(name)})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": .05}, daemon=True)
        root = f"http://127.0.0.1:{self.server.server_port}"
        self.url = root if protocol == "anthropic" else root + "/v1"

    def start(self):
        self.thread.start()
        return self

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def _forward(self, handler, path, body, headers=None):
        if self.protocol == "anthropic":
            if self.thinking == "low":
                body.pop("thinking", None)
        else:
            if self.thinking == "low":
                body["chat_template_kwargs"] = {**(body.get("chat_template_kwargs") or {}), "thinking": False,
                                                "enable_thinking": False}
            body.pop("reasoning_effort", None)
        if self.images:
            attach_images(body, self.images, self.protocol)
        started = time.monotonic()
        record = {"step": "agent", "startedAt": time.time()}
        status = 502
        try:
            path = path.removeprefix("/v1")
            response = self.upstream(path, body, headers) if headers else self.upstream(path, body)
            status = response.status
            handler.send_response(status)
            handler.send_header("Content-Type", response.headers.get("Content-Type", "application/json"))
            handler.send_header("Transfer-Encoding", "chunked")
            handler.end_headers()
            usage = None
            while True:
                chunk = response.read1(65536) if hasattr(response, "read1") else response.read(65536)
                if not chunk:
                    break
                if b'"usage"' in chunk:
                    usage = {**(usage or {}), **(_usage(chunk) or {})} or None
                handler.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
                handler.wfile.flush()
            handler.wfile.write(b"0\r\n\r\n")
            handler.wfile.flush()
            if usage:
                record.update(inputTokens=usage.get("prompt_tokens"), outputTokens=usage.get("completion_tokens"))
        except urllib.error.HTTPError as exc:
            status = exc.code
            payload = exc.read()[:4096]
            handler.send_response(exc.code)
            handler.send_header("Content-Type", "application/json")
            handler.send_header("Content-Length", str(len(payload)))
            handler.end_headers()
            handler.wfile.write(payload)
        except Exception as exc:  # noqa: BLE001 - the agent sees an upstream failure, never details
            record["error"] = type(exc).__name__
            try:
                handler.send_response(502)
                handler.send_header("Content-Length", "0")
                handler.end_headers()
            except Exception:  # noqa: BLE001
                pass
        record.update(ms=round((time.monotonic() - started) * 1000), status=status)
        with self.lock:
            self.calls.append(record)


def _usage(chunk):
    """Token counts in a stream chunk: chat-completions ``usage``, or Anthropic's ``message_start`` (input) and"""
    found = {}
    for line in chunk.split(b"\n"):
        line = line.strip()
        if not (line.startswith(b"data:") and b'"usage"' in line):
            continue
        try:
            event = json.loads(line[5:])
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        usage = event.get("usage") or (event.get("message") or {}).get("usage")
        if not isinstance(usage, dict):
            continue
        if usage.get("prompt_tokens") is not None:
            found.update(usage)
        for source, target in (("input_tokens", "prompt_tokens"), ("output_tokens", "completion_tokens")):
            if type(usage.get(source)) is int and usage[source] > 0:
                found[target] = usage[source]
    return found or None


def direct_upstream(base_url, key, timeout=600):
    """An upstream for ``ModelRelay`` that calls an OpenAI-compatible endpoint with a key (evaluation harness)."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def send(path, body, headers=None):
        request = urllib.request.Request(base_url.rstrip("/") + path, data=json.dumps(body).encode("utf-8"), method="POST",
                                         headers={"Content-Type": "application/json", "Authorization": "Bearer " + key,
                                                  **(headers or {})})
        return opener.open(request, timeout=timeout)
    return send


def gateway_upstream(gateway_base, service, step, token, timeout=600):
    """An upstream that goes through Core's model gateway passthrough (``/s/<service>~<step>/<rest>``) with the task's"""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def send(path, body, headers=None):
        url = f"{gateway_base.rstrip('/')}/s/{service}~{step}{path}"
        request = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST",
                                         headers={"Content-Type": "application/json", "Authorization": "Bearer " + token,
                                                  **(headers or {})})
        return opener.open(request, timeout=timeout)
    return send


class AcpSession:
    """One DSH process over ACP v1 (newline-delimited JSON-RPC on stdio)."""

    def __init__(self, install, args, cwd, env, allow_tool):
        executable, cli = install
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        self.process = subprocess.Popen([str(executable), "--expose-internals", str(cli), *args], cwd=str(cwd), env=env,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                        creationflags=flags)
        self.allow_tool = allow_tool
        self.pending, self.next_id, self.lock = {}, 1, threading.Lock()
        self.messages, self.tool_calls, self.denied = [], {}, []
        self.session_id = None
        self.closed = threading.Event()
        self.stderr = b""
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._drain, daemon=True).start()

    def _drain(self):
        for chunk in iter(lambda: self.process.stderr.read(4096), b""):
            self.stderr = (self.stderr + chunk)[-8192:]

    def _send(self, frame):
        line = json.dumps(frame, ensure_ascii=False).replace("\u2028", "\\u2028").replace("\u2029", "\\u2029") + "\n"
        try:
            self.process.stdin.write(line.encode("utf-8"))
            self.process.stdin.flush()
        except (OSError, ValueError):
            raise EngineError("engine-closed") from None

    def _read(self):
        for raw in self.process.stdout:
            try:
                frame = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(frame, dict):
                continue
            method = frame.get("method")
            if isinstance(method, str) and frame.get("id") is not None:
                self._answer(frame)
            elif isinstance(method, str):
                params = frame.get("params") or {}
                if method == "session/update" and params.get("sessionId") == self.session_id:
                    self._update(params.get("update") or {})
            else:
                waiter = self.pending.pop(frame.get("id"), None)
                if waiter is not None:
                    waiter["frame"] = frame
                    waiter["event"].set()
        self.closed.set()
        for waiter in list(self.pending.values()):
            waiter["event"].set()

    def _answer(self, frame):
        result, error = None, None
        if frame["method"] == "session/request_permission":
            params = frame.get("params") or {}
            title = str((params.get("toolCall") or {}).get("title") or "")
            options = [item for item in params.get("options") or [] if isinstance(item, dict)]
            allow = next((item["optionId"] for item in options if item.get("kind") == "allow_once"), None)
            if allow is not None and self.allow_tool(title):
                result = {"outcome": {"outcome": "selected", "optionId": allow}}
            else:
                self.denied.append(title)
                result = {"outcome": {"outcome": "cancelled"}}
        else:
            error = {"code": -32601, "message": "Method not found"}
        try:
            self._send({"jsonrpc": "2.0", "id": frame["id"], **({"error": error} if error else {"result": result})})
        except EngineError:
            pass

    def _update(self, update):
        kind = update.get("sessionUpdate")
        if kind == "agent_message_chunk":
            text = (update.get("content") or {}).get("text")
            if isinstance(text, str):
                self.messages.append(text)
        elif kind in ("tool_call", "tool_call_update"):
            identifier = str(update.get("toolCallId") or "")
            call = self.tool_calls.setdefault(identifier, {"startedAt": time.monotonic()})
            if update.get("title"):
                call["name"] = str(update["title"])
            if update.get("rawInput") is not None:
                call["input"] = update["rawInput"]
            if update.get("status") in ("completed", "failed"):
                call["status"] = update["status"]
                call["ms"] = round((time.monotonic() - call["startedAt"]) * 1000)
            if call.get("name") and not self.allow_tool(call["name"]):
                self.denied.append(call["name"])
                self.notify("session/cancel", {"sessionId": self.session_id})

    def request(self, method, params=None, timeout=None, cancelled=None):
        with self.lock:
            identifier = self.next_id
            self.next_id += 1
        waiter = {"event": threading.Event()}
        self.pending[identifier] = waiter
        self._send({"jsonrpc": "2.0", "id": identifier, "method": method, **({"params": params} if params is not None else {})})
        deadline = None if timeout is None else time.monotonic() + timeout
        notified = False
        while not waiter["event"].wait(.05):
            if cancelled is not None and cancelled() and not notified:
                notified = True
                if self.session_id:
                    self.notify("session/cancel", {"sessionId": self.session_id})
                deadline = time.monotonic() + 8
            if deadline is not None and time.monotonic() > deadline:
                self.pending.pop(identifier, None)
                raise EngineError("cancelled" if notified else "engine-timeout")
            if self.closed.is_set() and identifier in self.pending:
                break
        frame = waiter.get("frame")
        if frame is None:
            raise EngineError("engine-closed", self.stderr[-400:].decode("utf-8", "replace"))
        if frame.get("error"):
            raise EngineError("engine-error", str(frame["error"].get("message"))[:200])
        if notified:
            raise EngineError("cancelled")
        return frame.get("result")

    def notify(self, method, params=None):
        try:
            self._send({"jsonrpc": "2.0", "method": method, **({"params": params} if params is not None else {})})
        except EngineError:
            pass

    def close(self):
        if self.session_id and not self.closed.is_set():
            try:
                self.request("session/close", {"sessionId": self.session_id}, timeout=8)
            except EngineError:
                pass
        try:
            self.process.stdin.close()
        except OSError:
            pass
        try:
            self.process.wait(4)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(3)
