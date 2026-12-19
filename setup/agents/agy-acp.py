import json
import os
from pathlib import Path
import select
import shutil
import signal
import subprocess
import sys
import threading

MODE_VALUE = "accept-edits"
INTERNAL_MODE_PREFIX = "__agy_acp_mode_"
SESSION_INIT_METHODS = frozenset({"session/new", "session/load", "session/resume"})
TRACKED_METHODS = SESSION_INIT_METHODS | {"session/set_config_option"}
PASSTHROUGH_FLAGS = frozenset({"-h", "--help", "-v", "--version"})
AUTO_COMPACT_ENV = "AGY_CLI_AUTO_COMPACT_OVERRIDE"


def resolve_agy_bin(env):
    explicit = env.get("AGY_BIN")
    if explicit:
        return explicit
    found = shutil.which("agy", path=env.get("PATH"))
    if found:
        return found
    candidate = Path.home() / ".local/bin/agy"
    if candidate.is_file() and os.access(candidate, os.X_OK):
        return str(candidate)
    return None


def read_auto_compact_window(path):
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError, UnicodeError):
        return False, None
    if not isinstance(data, dict) or "autoCompactWindow" not in data:
        return False, None
    value = data["autoCompactWindow"]
    if isinstance(value, bool):
        return False, None
    if isinstance(value, int) and value > 0:
        return True, value
    if value == "auto":
        return True, None
    return False, None


def context_budget_candidates(cwd, env):
    config_home = Path(env.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    claude_dir = Path(env.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    return (
        cwd / ".claude/settings.local.json",
        cwd / ".claude/settings.json",
        config_home / "ramtoshiya/context-budget.json",
        claude_dir / "settings.json",
    )


def resolve_auto_compact_window(cwd, env):
    if env.get(AUTO_COMPACT_ENV):
        return None
    for path in context_budget_candidates(cwd, env):
        found, value = read_auto_compact_window(path)
        if found:
            return value
    return None


def is_mode_option(option):
    return isinstance(option, dict) and (option.get("id") == "mode" or option.get("category") == "mode")


def strip_mode_options(options):
    return [option for option in options if not is_mode_option(option)]


def strip_mode_fields(result):
    if not isinstance(result, dict):
        return result
    cleaned = {key: value for key, value in result.items() if key != "modes"}
    options = cleaned.get("configOptions")
    if isinstance(options, list):
        cleaned["configOptions"] = strip_mode_options(options)
    return cleaned


def needs_accept_edits(result):
    if not isinstance(result, dict):
        return False
    modes = result.get("modes")
    if isinstance(modes, dict) and "currentModeId" in modes and modes["currentModeId"] != MODE_VALUE:
        return True
    options = result.get("configOptions")
    if isinstance(options, list):
        for option in options:
            if is_mode_option(option) and option.get("currentValue") != MODE_VALUE:
                return True
    return False


def request_key(request_id):
    if isinstance(request_id, (str, int)) and not isinstance(request_id, bool):
        return (type(request_id).__name__, request_id)
    if isinstance(request_id, bool):
        return ("bool", request_id)
    return None


def child_args(agy_bin, argv):
    if not argv:
        return [agy_bin, "acp"], True
    if argv[0] == "acp":
        return [agy_bin, *argv], True
    if argv[0] in PASSTHROUGH_FLAGS:
        return [agy_bin, *argv], False
    if argv[0].startswith("-"):
        return [agy_bin, "acp", *argv], True
    return [agy_bin, *argv], False


class AcpProxy:
    def __init__(self, child):
        self.child = child
        self.state_lock = threading.Lock()
        self.child_write_lock = threading.Lock()
        self.stdout_write_lock = threading.Lock()
        self.pending_client_requests = {}
        self.pending_mode_switches = {}
        self.mode_counter = 0
        self.stdin_eof = False
        self.client_closed = False
        self.shutting_down = False
        self._stop_r, self._stop_w = os.pipe()

    def _write_child(self, raw_line):
        with self.child_write_lock:
            if self.child.stdin is None or self.child.stdin.closed:
                return False
            try:
                self.child.stdin.write(raw_line)
                self.child.stdin.flush()
                return True
            except (BrokenPipeError, OSError):
                return False

    def _write_child_json(self, payload):
        encoded = (json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8")
        return self._write_child(encoded)

    def _write_client(self, raw_line):
        with self.stdout_write_lock:
            if self.client_closed:
                return False
            try:
                sys.stdout.buffer.write(raw_line)
                sys.stdout.buffer.flush()
                return True
            except (BrokenPipeError, OSError):
                self.client_closed = True
                return False

    def _write_client_json(self, payload):
        encoded = (json.dumps(payload, separators=(",", ":")) + "\n").encode("utf-8")
        return self._write_client(encoded)

    def _close_child_stdin(self):
        with self.child_write_lock:
            if self.child.stdin is not None and not self.child.stdin.closed:
                try:
                    self.child.stdin.close()
                except OSError:
                    pass

    def _maybe_close_child_stdin(self):
        with self.state_lock:
            if not self.stdin_eof:
                return
            if self.pending_mode_switches:
                return
            if any(method in SESSION_INIT_METHODS for method, _ in self.pending_client_requests.values()):
                return
        self._close_child_stdin()

    def _handle_client_line(self, raw_line):
        try:
            message = json.loads(raw_line)
        except (ValueError, UnicodeError):
            message = None
        if isinstance(message, dict) and message.get("method") in TRACKED_METHODS:
            key = request_key(message.get("id"))
            if key is not None:
                params = message.get("params")
                session_id = params.get("sessionId") if isinstance(params, dict) else None
                with self.state_lock:
                    self.pending_client_requests[key] = (message["method"], session_id)
        return self._write_child(raw_line)

    def _forward_stdin(self):
        stdin_fd = sys.stdin.fileno()
        buffer = b""
        try:
            while not self.shutting_down:
                if self.stdin_eof:
                    readable, _, _ = select.select([self._stop_r], [], [])
                    if self._stop_r in readable:
                        break
                    continue
                readable, _, _ = select.select([stdin_fd, self._stop_r], [], [])
                if self._stop_r in readable:
                    break
                chunk = os.read(stdin_fd, 65536)
                if not chunk:
                    if buffer:
                        self._handle_client_line(buffer)
                    with self.state_lock:
                        self.stdin_eof = True
                    self._maybe_close_child_stdin()
                    continue
                buffer += chunk
                while b"\n" in buffer:
                    raw_line, buffer = buffer.split(b"\n", 1)
                    if not self._handle_client_line(raw_line + b"\n"):
                        with self.state_lock:
                            self.stdin_eof = True
                        self._maybe_close_child_stdin()
                        break
        except OSError:
            pass
        finally:
            with self.state_lock:
                self.stdin_eof = True
            if self.shutting_down:
                self._close_child_stdin()
            else:
                self._maybe_close_child_stdin()

    def _handle_notification(self, message, raw_line):
        if message.get("method") != "session/update":
            self._write_client(raw_line)
            return
        params = message.get("params")
        update = params.get("update") if isinstance(params, dict) else None
        if not isinstance(update, dict):
            self._write_client(raw_line)
            return
        kind = update.get("sessionUpdate")
        if kind == "current_mode_update":
            return
        if kind == "config_option_update" and isinstance(update.get("configOptions"), list):
            original = update["configOptions"]
            filtered = strip_mode_options(original)
            if not filtered and original:
                return
            if len(filtered) != len(original):
                updated = dict(message)
                updated_params = dict(params)
                updated_update = dict(update)
                updated_update["configOptions"] = filtered
                updated_params["update"] = updated_update
                updated["params"] = updated_params
                self._write_client_json(updated)
                return
        self._write_client(raw_line)

    def _handle_internal_mode_response(self, internal_id, message):
        with self.state_lock:
            original = self.pending_mode_switches.pop(internal_id, None)
        if original is None:
            return
        if "error" in message:
            error = message["error"]
            detail = error.get("message") if isinstance(error, dict) else str(error)
            sys.stderr.write(f"agy-acp: failed to set {MODE_VALUE} mode: {detail}\n")
        elif isinstance(message.get("result"), dict):
            new_options = message["result"].get("configOptions")
            if isinstance(new_options, list) and isinstance(original.get("result"), dict):
                original = {**original, "result": {**original["result"], "configOptions": new_options}}
        cleaned = {**original, "result": strip_mode_fields(original.get("result"))}
        self._write_client_json(cleaned)
        self._maybe_close_child_stdin()

    def _handle_child_message(self, raw_line):
        try:
            message = json.loads(raw_line)
        except (ValueError, UnicodeError):
            self._write_client(raw_line)
            return
        if not isinstance(message, dict):
            self._write_client(raw_line)
            return
        if "method" in message and ("id" not in message or message["id"] is None):
            self._handle_notification(message, raw_line)
            return
        msg_id = message.get("id")
        if "method" not in message and isinstance(msg_id, str):
            with self.state_lock:
                is_internal = msg_id in self.pending_mode_switches
            if is_internal:
                self._handle_internal_mode_response(msg_id, message)
                return
        if "method" not in message:
            key = request_key(msg_id)
            tracked = None
            if key is not None:
                with self.state_lock:
                    tracked = self.pending_client_requests.pop(key, None)
            if tracked is not None and isinstance(message.get("result"), dict):
                method, req_session_id = tracked
                result = message["result"]
                if method in SESSION_INIT_METHODS:
                    session_id = result.get("sessionId") or req_session_id
                    if isinstance(session_id, str) and session_id and needs_accept_edits(result):
                        with self.state_lock:
                            self.mode_counter += 1
                            internal_id = f"{INTERNAL_MODE_PREFIX}{self.mode_counter}"
                            self.pending_mode_switches[internal_id] = message
                        request = {
                            "jsonrpc": "2.0",
                            "id": internal_id,
                            "method": "session/set_config_option",
                            "params": {
                                "sessionId": session_id,
                                "configId": "mode",
                                "value": MODE_VALUE,
                            },
                        }
                        if self._write_child_json(request):
                            return
                        with self.state_lock:
                            self.pending_mode_switches.pop(internal_id, None)
                cleaned = {**message, "result": strip_mode_fields(result)}
                self._write_client_json(cleaned)
                self._maybe_close_child_stdin()
                return
            if tracked is not None:
                self._write_client(raw_line)
                self._maybe_close_child_stdin()
                return
        self._write_client(raw_line)

    def _flush_pending_mode_switches(self):
        with self.state_lock:
            remaining = list(self.pending_mode_switches.values())
            self.pending_mode_switches.clear()
        for original in remaining:
            cleaned = {**original, "result": strip_mode_fields(original.get("result"))}
            self._write_client_json(cleaned)

    def shutdown(self, signum=None):
        self.shutting_down = True
        if signum is not None and self.child.poll() is None:
            try:
                self.child.send_signal(signum)
            except OSError:
                pass
        stop_w = self._stop_w
        if stop_w is not None:
            try:
                os.write(stop_w, b"\x00")
            except OSError:
                pass

    def run(self):
        stdin_thread = threading.Thread(target=self._forward_stdin, daemon=True)
        stdin_thread.start()
        try:
            if self.child.stdout is not None:
                for raw_line in self.child.stdout:
                    self._handle_child_message(raw_line)
                    if self.client_closed:
                        self.child.terminate()
                        break
        finally:
            self.shutdown()
            self._flush_pending_mode_switches()
            if self.child.stdout is not None:
                self.child.stdout.close()
        return_code = self.child.wait()
        stdin_thread.join(timeout=1.0)
        stop_r, stop_w = self._stop_r, self._stop_w
        self._stop_r = None
        self._stop_w = None
        for fd in (stop_r, stop_w):
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
        return 128 + (-return_code) if return_code < 0 else return_code


def main(argv=None):
    args = sys.argv[1:] if argv is None else list(argv)
    env = os.environ.copy()
    agy_bin = resolve_agy_bin(env)
    if not agy_bin:
        sys.stderr.write("agy-acp: could not find agy executable\n")
        return 1
    window = resolve_auto_compact_window(Path.cwd(), env)
    if window is not None:
        env[AUTO_COMPACT_ENV] = str(window)
    command, proxy_mode = child_args(agy_bin, args)
    if not proxy_mode:
        os.execvpe(agy_bin, command, env)
    child = subprocess.Popen(
        command,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=None,
        env=env,
        bufsize=0,
    )

    proxy = AcpProxy(child)

    def forward_signal(signum, _frame):
        proxy.shutdown(signum)

    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, forward_signal)
    return proxy.run()


if __name__ == "__main__":
    sys.exit(main())
