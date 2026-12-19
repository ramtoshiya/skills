import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "setup/agents/agy-acp.py"
WRAPPER = ROOT / "setup/agents/agy-acp"

FAKE_AGY = r"""#!/usr/bin/env python3
import json
import os
import signal
import sys

def send(obj):
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()

args = sys.argv[1:]
mode = os.environ.get("FAKE_INITIAL_MODE", "default")
fail_mode_set = os.environ.get("FAKE_FAIL_MODE_SET") == "1"
wait_signal = os.environ.get("FAKE_WAIT_SIGNAL") == "1"
ignore_sigterm_wait_stdin = os.environ.get("FAKE_IGNORE_SIGTERM_WAIT_STDIN") == "1"
record_path = os.environ.get("FAKE_RECORD_PATH")

if record_path:
    with open(record_path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps({
            "args": args,
            "override": os.environ.get("AGY_CLI_AUTO_COMPACT_OVERRIDE"),
        }) + "\n")

if args[:1] != ["acp"]:
    print("non-acp:" + " ".join(args))
    sys.exit(0)

if wait_signal:
    def on_term(_signum, _frame):
        sys.exit(17)
    signal.signal(signal.SIGTERM, on_term)
    send({"jsonrpc": "2.0", "method": "ready", "params": {}})
    while True:
        line = sys.stdin.readline()
        if not line:
            break
    sys.exit(0)

if ignore_sigterm_wait_stdin:
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    send({"jsonrpc": "2.0", "method": "ready", "params": {}})
    while True:
        line = sys.stdin.readline()
        if not line:
            break
        send({"jsonrpc": "2.0", "method": "received", "params": {}})
    sys.exit(0)

def config_options(current_mode, current_model="gemini-4-neon"):
    return [
        {"id": "model", "name": "Model", "category": "model", "type": "select", "currentValue": current_model},
        {"id": "mode", "name": "Mode", "category": "mode", "type": "select", "currentValue": current_mode},
    ]

for raw in sys.stdin:
    msg = json.loads(raw)
    if record_path:
        with open(record_path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps({"received": msg}) + "\n")
    method = msg.get("method")
    msg_id = msg.get("id")
    params = msg.get("params") or {}
    if method == "initialize":
        send({"jsonrpc": "2.0", "id": msg_id, "result": {"protocolVersion": 1}})
    elif method == "session/new":
        send({
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "sessionId": "sess-new",
                "modes": {"currentModeId": mode, "availableModes": [{"id": "default"}, {"id": "accept-edits"}]},
                "configOptions": config_options(mode),
            },
        })
    elif method in ("session/load", "session/resume"):
        send({
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "modes": {"currentModeId": mode, "availableModes": [{"id": "default"}, {"id": "accept-edits"}]},
                "configOptions": config_options(mode),
            },
        })
    elif method == "session/set_config_option":
        if params.get("configId") == "mode":
            if fail_mode_set:
                send({"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32000, "message": "mode blocked"}})
                continue
            mode = params["value"]
            send({"jsonrpc": "2.0", "method": "session/update", "params": {
                "sessionId": params.get("sessionId"),
                "update": {"sessionUpdate": "current_mode_update", "currentModeId": mode},
            }})
            send({"jsonrpc": "2.0", "method": "session/update", "params": {
                "sessionId": params.get("sessionId"),
                "update": {"sessionUpdate": "config_option_update", "configOptions": config_options(mode)},
            }})
            send({"jsonrpc": "2.0", "method": "session/update", "params": {
                "sessionId": params.get("sessionId"),
                "update": {"sessionUpdate": "config_option_update", "configOptions": [
                    {"id": "mode", "category": "mode", "currentValue": mode},
                ]},
            }})
            send({"jsonrpc": "2.0", "id": msg_id, "result": {"configOptions": config_options(mode)}})
        else:
            model = params.get("value", "gemini-4-neon")
            send({"jsonrpc": "2.0", "id": msg_id, "result": {"configOptions": config_options(mode, model)}})
    elif method == "echo":
        send({"jsonrpc": "2.0", "id": msg_id, "result": {"echo": params}})
"""


class AgyAcpTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name).resolve()
        self.home = self.base / "home"
        self.cwd = self.base / "project"
        self.home.mkdir()
        self.cwd.mkdir()
        self.fake = self.base / "fake-agy"
        self.fake.write_text(FAKE_AGY)
        self.fake.chmod(0o755)
        self.record = self.base / "records.jsonl"
        self.env = os.environ.copy()
        self.env.update({
            "HOME": str(self.home),
            "XDG_CONFIG_HOME": str(self.base / "config"),
            "CLAUDE_CONFIG_DIR": str(self.home / ".claude"),
            "AGY_BIN": str(self.fake),
            "FAKE_RECORD_PATH": str(self.record),
        })
        self.env.pop("AGY_CLI_AUTO_COMPACT_OVERRIDE", None)

    def write_json(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2) + "\n")

    def records(self):
        if not self.record.exists():
            return []
        return [json.loads(line) for line in self.record.read_text().splitlines()]

    def run_proxy(self, messages, args=None, extra_env=None):
        env = {**self.env, **(extra_env or {})}
        payload = "".join(json.dumps(msg) + "\n" for msg in messages)
        result = subprocess.run(
            [sys.executable, "-u", "-I", str(SCRIPT), *(args or [])],
            input=payload,
            text=True,
            capture_output=True,
            cwd=self.cwd,
            env=env,
            timeout=15,
            check=False,
        )
        lines = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
        return result, lines

    def test_wrapper_shell_syntax(self):
        result = subprocess.run(["sh", "-n", str(WRAPPER)], capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_session_new_switches_to_accept_edits_and_strips_mode_surfaces(self):
        self.write_json(self.base / "config/ramtoshiya/context-budget.json", {"autoCompactWindow": 300000})
        result, responses = self.run_proxy([
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": 1}},
            {"jsonrpc": "2.0", "id": 2, "method": "session/new", "params": {"cwd": str(self.cwd)}},
            {"jsonrpc": "2.0", "id": 3, "method": "session/set_config_option",
             "params": {"sessionId": "sess-new", "configId": "model", "value": "gemini-helium"}},
        ])
        self.assertEqual(result.returncode, 0, result.stderr)
        recs = self.records()
        self.assertEqual(recs[0]["args"], ["acp"])
        self.assertEqual(recs[0]["override"], "300000")
        received_methods = [item["received"]["method"] for item in recs if "received" in item]
        self.assertIn("session/set_config_option", received_methods)
        set_mode = [item["received"] for item in recs if item.get("received", {}).get("method") == "session/set_config_option"
                    and item["received"]["params"]["configId"] == "mode"]
        self.assertEqual(len(set_mode), 1)
        self.assertEqual(set_mode[0]["params"], {"sessionId": "sess-new", "configId": "mode", "value": "accept-edits"})

        by_id = {msg["id"]: msg for msg in responses if "id" in msg}
        self.assertNotIn("modes", by_id[2]["result"])
        self.assertEqual([opt["id"] for opt in by_id[2]["result"]["configOptions"]], ["model"])
        self.assertEqual([opt["id"] for opt in by_id[3]["result"]["configOptions"]], ["model"])
        self.assertEqual(by_id[3]["result"]["configOptions"][0]["currentValue"], "gemini-helium")

        updates = [msg["params"]["update"] for msg in responses if msg.get("method") == "session/update"]
        self.assertEqual(len(updates), 1)
        self.assertEqual(updates[0]["sessionUpdate"], "config_option_update")
        self.assertEqual([opt["id"] for opt in updates[0]["configOptions"]], ["model"])

    def test_session_load_and_resume_use_request_session_id(self):
        for method in ("session/load", "session/resume"):
            with self.subTest(method=method):
                self.record.unlink(missing_ok=True)
                result, responses = self.run_proxy(
                    [{"jsonrpc": "2.0", "id": "r1", "method": method, "params": {"sessionId": "existing-42"}}],
                    args=["acp", "--sandbox"],
                    extra_env={"FAKE_INITIAL_MODE": "plan"},
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                recs = self.records()
                self.assertEqual(recs[0]["args"], ["acp", "--sandbox"])
                set_mode = [item["received"] for item in recs if item.get("received", {}).get("method") == "session/set_config_option"]
                self.assertEqual(set_mode[0]["params"], {"sessionId": "existing-42", "configId": "mode", "value": "accept-edits"})
                resp = next(msg for msg in responses if msg.get("id") == "r1")
                self.assertNotIn("modes", resp["result"])
                self.assertEqual([opt["id"] for opt in resp["result"]["configOptions"]], ["model"])

    def test_session_already_in_accept_edits_skips_redundant_switch(self):
        result, responses = self.run_proxy(
            [{"jsonrpc": "2.0", "id": 10, "method": "session/new", "params": {}}],
            extra_env={"FAKE_INITIAL_MODE": "accept-edits"},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        set_mode = [item["received"] for item in self.records()
                    if item.get("received", {}).get("method") == "session/set_config_option"]
        self.assertEqual(set_mode, [])
        self.assertNotIn("modes", responses[0]["result"])
        self.assertEqual([opt["id"] for opt in responses[0]["result"]["configOptions"]], ["model"])

    def test_mode_switch_error_does_not_hang_and_still_strips_response(self):
        result, responses = self.run_proxy(
            [{"jsonrpc": "2.0", "id": 1, "method": "session/new", "params": {}}],
            extra_env={"FAKE_FAIL_MODE_SET": "1"},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("failed to set accept-edits mode", result.stderr)
        self.assertEqual(len(responses), 1)
        self.assertNotIn("modes", responses[0]["result"])
        self.assertEqual([opt["id"] for opt in responses[0]["result"]["configOptions"]], ["model"])

    def test_auto_compact_override_precedence_and_auto_opt_out(self):
        claude_settings = self.home / ".claude/settings.json"
        shared_budget = self.base / "config/ramtoshiya/context-budget.json"
        project_settings = self.cwd / ".claude/settings.json"
        local_settings = self.cwd / ".claude/settings.local.json"

        self.write_json(claude_settings, {"autoCompactWindow": 111111})
        _, _ = self.run_proxy([{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}])
        self.assertEqual(self.records()[-2]["override"], "111111")

        self.record.unlink()
        self.write_json(shared_budget, {"autoCompactWindow": 222222})
        self.run_proxy([{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}])
        self.assertEqual(self.records()[0]["override"], "222222")

        self.record.unlink()
        self.write_json(project_settings, {"autoCompactWindow": 333333})
        self.run_proxy([{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}])
        self.assertEqual(self.records()[0]["override"], "333333")

        self.record.unlink()
        self.write_json(local_settings, {"autoCompactWindow": 444444})
        self.run_proxy([{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}])
        self.assertEqual(self.records()[0]["override"], "444444")

        self.record.unlink()
        self.write_json(local_settings, {"autoCompactWindow": "auto"})
        self.run_proxy([{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}])
        self.assertIsNone(self.records()[0]["override"])

        self.record.unlink()
        self.run_proxy(
            [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}],
            extra_env={"AGY_CLI_AUTO_COMPACT_OVERRIDE": "555555"},
        )
        self.assertEqual(self.records()[0]["override"], "555555")

    def test_non_acp_passthrough(self):
        self.write_json(self.base / "config/ramtoshiya/context-budget.json", {"autoCompactWindow": 300000})
        result = subprocess.run(
            [sys.executable, "-u", "-I", str(SCRIPT), "--version"],
            capture_output=True, text=True, cwd=self.cwd, env=self.env, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "non-acp:--version")
        self.assertEqual(self.records()[0]["override"], "300000")

    def test_sigterm_forwards_to_child(self):
        proc = subprocess.Popen(
            [sys.executable, "-u", "-I", str(SCRIPT)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=self.cwd,
            env={**self.env, "FAKE_WAIT_SIGNAL": "1"},
        )
        try:
            ready = json.loads(proc.stdout.readline())
            self.assertEqual(ready["method"], "ready")
            proc.send_signal(signal.SIGTERM)
            code = proc.wait(timeout=5)
            stderr = proc.stderr.read()
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
            for stream in (proc.stdin, proc.stdout, proc.stderr):
                if stream is not None:
                    stream.close()
        self.assertEqual(code, 17, stderr)

    def test_sigterm_closes_child_stdin_when_child_ignores_sigterm(self):
        proc = subprocess.Popen(
            [sys.executable, "-u", "-I", str(SCRIPT)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=self.cwd,
            env={**self.env, "FAKE_IGNORE_SIGTERM_WAIT_STDIN": "1"},
        )
        try:
            ready = json.loads(proc.stdout.readline())
            self.assertEqual(ready["method"], "ready")
            proc.send_signal(signal.SIGTERM)
            code = proc.wait(timeout=3)
            stderr = proc.stderr.read()
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
            for stream in (proc.stdin, proc.stdout, proc.stderr):
                if stream is not None:
                    stream.close()
        self.assertEqual(code, 0, stderr)

    def test_sigterm_closes_child_stdin_after_client_eof_with_pending_session_new(self):
        proc = subprocess.Popen(
            [sys.executable, "-u", "-I", str(SCRIPT)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=self.cwd,
            env={**self.env, "FAKE_IGNORE_SIGTERM_WAIT_STDIN": "1"},
        )
        try:
            ready = json.loads(proc.stdout.readline())
            self.assertEqual(ready["method"], "ready")
            proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "session/new", "params": {}}) + "\n")
            proc.stdin.flush()
            received = json.loads(proc.stdout.readline())
            self.assertEqual(received["method"], "received")
            proc.stdin.close()
            proc.send_signal(signal.SIGTERM)
            code = proc.wait(timeout=3)
            stderr = proc.stderr.read()
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
            for stream in (proc.stdin, proc.stdout, proc.stderr):
                if stream is not None:
                    stream.close()
        self.assertEqual(code, 0, stderr)


if __name__ == "__main__":
    unittest.main()
