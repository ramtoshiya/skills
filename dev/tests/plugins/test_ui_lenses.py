import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[3] / "plugins/ramtoshiya/skills/ui-lenses/scripts/ui-lenses"
GIT_ENV = {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}

CANARY = """export function Detail({ open, endpoint }) {
  return open ? (
    <div role="dialog" className="fixed inset-0 z-50" title={endpoint}>
      <div className="w-80">details</div>
    </div>
  ) : null;
}
"""


def done(findings):
    return {"status": "done", "session": "s", "seconds": 1, "tokens": {"input": 1, "cache_write": 0, "cache_read": 0, "output": 1},
            "findings": findings}


def finding(rule, **resolution):
    return {"rule": rule, "where": "a.tsx:1", "summary": "s", "fix": "f", **resolution}


class Repo:
    def __init__(self, root: Path):
        self.root = root
        self.env = {**os.environ, **GIT_ENV, "TMPDIR": str(root.parent)}
        self.git("init", "-q", "-b", "main")
        self.commit("base", {"README.md": "x\n"})

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.root, env=self.env, capture_output=True, text=True, check=True).stdout.strip()

    def write(self, files):
        for name, text in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text if isinstance(text, str) else json.dumps(text))

    def commit(self, message, files):
        self.write(files)
        self.git("add", "-A")
        self.git("commit", "-qm", message)
        return self.git("rev-parse", "HEAD")

    def run(self, *args, stdin=None, env=None):
        return subprocess.run([str(SCRIPT), *args], cwd=self.root, env={**self.env, **(env or {})}, input=stdin,
                              capture_output=True, text=True, check=False)

    def hook(self, event, payload, host="claude"):
        args = ["hook", event] + (["--host", host] if host != "claude" else [])
        result = self.run(*args, stdin=json.dumps(payload))
        self_check = result.returncode
        assert self_check == 0, result.stderr
        return json.loads(result.stdout) if result.stdout.strip() else None


class UiLensesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        (Path(self.temp.name) / "repo").mkdir()
        self.repo = Repo(Path(self.temp.name) / "repo")
        self.base = self.repo.git("rev-parse", "HEAD")

    def tearDown(self):
        self.temp.cleanup()

    def test_a_diff_without_ui_files_needs_no_lens(self):
        head = self.repo.commit("docs", {"tools/x.py": "transition = 1\n", "src/a.test.tsx": '<p title="x" />\n'})
        result = self.repo.run("precheck", "--base", self.base, "--head", head)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("no lens applies", result.stdout)

    def test_the_canary_defects_select_their_lenses_and_guides(self):
        head = self.repo.commit("ui", {"src/a.tsx": CANARY, "src/a.css": ".m { transition: width 300ms ease; }\n"})
        result = self.repo.run("precheck", "--base", self.base, "--head", head)
        self.assertEqual(result.returncode, 1)
        self.assertIn("src/a.tsx:3 title tooltip", result.stdout)
        self.assertIn("src/a.tsx:3 overlay", result.stdout)
        self.assertIn("src/a.css:1 motion", result.stdout)
        self.assertIn("guides: tooltip, dialog", result.stdout)
        self.assertIn("Result: run 2 lens reviewers: mwg, emil.", result.stdout)

    def test_verify_names_each_lens_without_a_record(self):
        head = self.repo.commit("ui", {"src/a.tsx": CANARY})
        result = self.repo.run("verify", "--base", self.base, "--head", head)
        self.assertEqual(result.returncode, 1)
        self.assertIn("mwg: no review record. Spawn its reviewer with the brief from", result.stdout)

    def test_verify_checks_each_resolution(self):
        cases = (
            ({"resolution": "fixed"}, 0, "every lens is reviewed and resolved"),
            ({"resolution": "rejected", "reason": "the overlay is Base UI's"}, 0, "every lens is reviewed and resolved"),
            ({}, 1, "set \"resolution\" to fixed, rejected, or encoded"),
            ({"resolution": "rejected"}, 1, "a rejected finding needs a \"reason\""),
            ({"resolution": "encoded", "encoded": "missing.ts"}, 1, "that file must exist"),
        )
        for resolution, code, message in cases:
            with self.subTest(resolution=resolution):
                head = self.repo.commit("ui", {"src/a.tsx": CANARY + f"// {resolution}\n",
                                               ".ui-lenses/reviews/r.json": {"lenses": {"mwg": done([finding("dialog", **resolution)])}}})
                result = self.repo.run("verify", "--base", self.base, "--head", head)
                self.assertEqual(result.returncode, code, result.stdout)
                self.assertIn(message, result.stdout)

    def test_a_done_lens_needs_its_cost(self):
        entry = {**done([]), "seconds": None}
        head = self.repo.commit("ui", {"src/a.tsx": CANARY, ".ui-lenses/reviews/r.json": {"lenses": {"mwg": entry}}})
        result = self.repo.run("verify", "--base", self.base, "--head", head)
        self.assertEqual(result.returncode, 1)
        self.assertIn("cost <session>", result.stdout)

    def test_a_rule_fixed_in_an_earlier_review_must_be_encoded(self):
        earlier = self.repo.commit("first", {"src/b.tsx": CANARY, "rules.ts": "x\n",
                                             ".ui-lenses/reviews/first.json": {"lenses": {"mwg": done([finding("tooltip", resolution="fixed")])}}})
        head = self.repo.commit("again", {"src/a.tsx": CANARY,
                                          ".ui-lenses/reviews/again.json": {"lenses": {"mwg": done([finding("tooltip", resolution="fixed")])}}})
        result = self.repo.run("verify", "--base", earlier, "--head", head)
        self.assertEqual(result.returncode, 1)
        self.assertIn("so it recurs", result.stdout)
        head = self.repo.commit("encoded", {".ui-lenses/reviews/again.json": {"lenses": {"mwg": done([finding("tooltip", resolution="encoded", encoded="rules.ts")])}}})
        self.assertEqual(self.repo.run("verify", "--base", earlier, "--head", head).returncode, 0)

    def test_a_repository_lens_reads_its_prompt_next_to_the_config(self):
        config = {"lenses": {"design": {"prompt": "design.md", "row": "opus high", "before": "shape it",
                                        "triggers": [{"name": "token", "path": "\\.css$", "line": "--[\\w-]+:"}]}}}
        self.repo.commit("config", {".ui-lenses/config.json": config, ".ui-lenses/design.md": "Lens: the design system.\n"})
        base = self.repo.git("rev-parse", "HEAD")
        head = self.repo.commit("token", {"src/a.css": ":root { --faint: #ccc; }\n", "src/b.tsx": "<p>a</p>\n"})
        result = self.repo.run("brief", "design", "--base", base, "--head", head)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Lens: the design system.", result.stdout)
        self.assertIn("src/a.css:1 token", result.stdout)
        self.assertIn("-- src/a.css src/b.tsx`", result.stdout)

    def test_the_edit_hook_names_each_before_step_once_per_session(self):
        edit = {"session_id": "one", "tool_name": "Edit", "tool_input": {
            "file_path": str(self.repo.root / "src/a.tsx"), "old_string": "", "new_string": '<p title="x">a</p>'}}
        self.repo.write({"src/a.tsx": '<p title="x">a</p>\n'})
        note = self.repo.hook("post-edit", edit)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("mwg, title tooltip", note)
        self.assertIn("mwg retrieve tooltip", note)
        self.assertIsNone(self.repo.hook("post-edit", edit))
        self.assertIsNone(self.repo.hook("post-edit", {**edit, "tool_input": {**edit["tool_input"], "file_path": str(self.repo.root / "README.md")}}))

    def test_the_stop_hook_holds_a_session_with_unreviewed_ui_until_a_record_resolves_it(self):
        self.repo.write({"src/a.tsx": CANARY})
        self.repo.hook("post-edit", {"session_id": "two", "tool_name": "Write", "tool_input": {
            "file_path": str(self.repo.root / "src/a.tsx"), "content": CANARY}})
        blocked = self.repo.hook("stop", {"session_id": "two"})
        self.assertEqual(blocked["decision"], "block")
        self.assertIn("mwg: no review record", blocked["reason"])
        self.assertIsNone(self.repo.hook("stop", {"session_id": "two", "stop_hook_active": True}))
        self.repo.write({".ui-lenses/reviews/r.json": {"lenses": {"mwg": {"status": "pending"}}}})
        self.assertIsNone(self.repo.hook("stop", {"session_id": "two"}))
        self.assertIsNone(self.repo.hook("stop", {"session_id": "other"}))

    def test_the_gate_refuses_the_landing_command_until_the_branch_resolves_its_lenses(self):
        self.repo.commit("config", {".ui-lenses/config.json": {"gate": "(^|\\s)\\./land\\b"}})
        self.repo.git("checkout", "-qb", "work")
        self.repo.commit("ui", {"src/a.tsx": CANARY})
        land = {"tool_input": {"command": "./land"}, "cwd": str(self.repo.root)}
        denied = self.repo.hook("pre-bash", land)["hookSpecificOutput"]
        self.assertEqual(denied["permissionDecision"], "deny")
        self.assertIn("mwg: no review record", denied["permissionDecisionReason"])
        self.assertIsNone(self.repo.hook("pre-bash", {**land, "tool_input": {"command": "git status"}}))
        self.repo.commit("review", {".ui-lenses/reviews/r.json": {"lenses": {"mwg": done([]), "emil": done([])}}})
        self.assertIsNone(self.repo.hook("pre-bash", land))

    def test_the_gate_matches_only_commands_that_run_the_landing_command(self):
        gate = "(^|[\\s;&|(])(\\./land|sh\\s+land|tools/check/land\\.ts)(\\s|$|[;&|)])"
        self.repo.commit("config", {".ui-lenses/config.json": {"gate": gate}})
        self.repo.git("checkout", "-qb", "work")
        self.repo.commit("ui", {"src/a.tsx": CANARY})
        (self.repo.root / "x").mkdir()
        cases = {
            "./land": True,
            "cd x && ./land": True,
            "(./land)": True,
            'bash -c "./land"': True,
            "sh -c './land'": True,
            "/bin/bash -lc 'git status && ./land'": True,
            "FOO=1 ./land --now": True,
            "if true; then ./land; fi": True,
            "echo $(./land)": True,
            'echo "$(./land)"': True,
            "echo `./land`": True,
            "echo `true` && ./land": True,
            "echo '$(x)' \"it's\" && ./land": True,
            "eval ./land": True,
            "sh land": True,
            "node tools/check/land.ts": True,
            'bb mail send thr_1 --message "I will run ./land next"': False,
            "bb mail send thr_1 --message 'before ./land and sh land'": False,
            'git commit -m "gate the ./land step"': False,
            "git status # ./land": False,
            "cat <<EOF\n./land\nEOF": False,
            'grep -c "./land" notes.txt': False,
            'echo ok && bb mail send t --message "./land"': False,
            'echo "`date` ./land"': False,
        }
        for command, gated in cases.items():
            with self.subTest(command=command):
                output = self.repo.hook("pre-bash", {"tool_input": {"command": command}, "cwd": str(self.repo.root)})
                self.assertEqual(output is not None, gated, output)

    def test_retrieve_fetches_each_guide_alone_and_leaves_no_temporary_file(self):
        bin_dir = Path(self.temp.name) / "bin"
        bin_dir.mkdir()
        fake = bin_dir / "npx"
        fake.write_text("#!/bin/sh\n"
                        "touch \"$TMPDIR/mwg-guide-leftover.md\"\n"
                        "case \"$4\" in summarizer) echo 'Volatile features require explicit project opt-in.' >&2; exit 1;; esac\n"
                        "printf -- '--- Guide for %s ---\\n' \"$4\"\n"
                        "head -c 30000 /dev/zero | tr '\\0' x\n")
        fake.chmod(0o755)
        env = {"PATH": f"{bin_dir}:{os.environ['PATH']}"}
        first = self.repo.run("mwg", "retrieve", "summarizer,dialog", env=env)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertTrue(first.stdout.startswith("gated: summarizer"))
        self.assertIn("--- Guide for dialog ---", first.stdout)
        self.assertIn("[page 1 of 2. Next:", first.stdout)
        second = self.repo.run("mwg", "retrieve", "summarizer,dialog", "--page", "2", env=env)
        self.assertIn("[page 2 of 2.]", second.stdout)
        self.assertEqual(list(Path(self.temp.name).glob("ui-lenses-mwg-*")), [])

    def test_antigravity_hooks_translate_io_and_queue_pending_notes(self):
        self.repo.commit("config", {".ui-lenses/config.json": {"gate": "(^|\\s)\\./land\\b"}})
        self.repo.git("checkout", "-qb", "work")
        self.repo.write({"src/a.tsx": CANARY})
        failed = {"conversationId": "ag-1", "toolCall": {"name": "edit_file", "args": {
            "Path": str(self.repo.root / "src/a.tsx"), "Target": "", "Replacement": '<p title="x">a</p>'}},
            "error": "edit failed"}
        self.assertEqual(self.repo.hook("post-edit", failed, host="antigravity"), {})
        state_file = Path(self.repo.env["TMPDIR"]) / "ui-lenses/ag-1.json"
        self.assertFalse(state_file.exists())
        edit = {"conversationId": "ag-1", "toolCall": {"name": "write_file", "args": {
            "Path": str(self.repo.root / "src/a.tsx"), "Content": CANARY}}}
        self.assertEqual(self.repo.hook("post-edit", edit, host="antigravity"), {})
        pending = json.loads(state_file.read_text())["pending"]
        self.assertTrue(any("mwg, title tooltip" in note for note in pending), pending)
        continued = self.repo.hook("stop", {"conversationId": "ag-1"}, host="antigravity")
        self.assertEqual(continued["decision"], "continue")
        self.assertIn("mwg: no review record", continued["reason"])
        self.assertEqual(self.repo.hook("stop", {"conversationId": "ag-1", "continuationActive": True}, host="antigravity"), {})
        self.repo.commit("ui", {"src/a.tsx": CANARY})
        land = {"cwd": str(self.repo.root), "toolCall": {"name": "run_command", "args": {"CommandLine": "./land"}}}
        self.assertEqual(self.repo.hook("pre-bash", land, host="antigravity")["decision"], "deny")
        clean = {"cwd": str(self.repo.root), "toolCall": {"name": "run_command", "args": {"CommandLine": "git status"}}}
        self.assertEqual(self.repo.hook("pre-bash", clean, host="antigravity"), {"decision": "allow"})

    def test_antigravity_stop_skips_compact_turn_and_blocks_normal_turns(self):
        self.repo.write({"src/a.tsx": CANARY})
        edit = {"conversationId": "ag-compact", "toolCall": {"name": "write_file", "args": {
            "Path": str(self.repo.root / "src/a.tsx"), "Content": CANARY}}}
        self.assertEqual(self.repo.hook("post-edit", edit, host="antigravity"), {})
        normal = {"hookEventName": "Stop", "conversationId": "ag-compact", "continuationActive": False,
                  "terminationReason": "NO_TOOL_CALL", "lastUserInput": "Reply with OK only."}
        compact = {**normal, "terminationReason": "TERMINAL_CUSTOM_HOOK", "lastUserInput": "/compact"}
        after = {**normal, "lastUserInput": "Reply with BYE only."}
        blocked_before = self.repo.hook("stop", normal, host="antigravity")
        self.assertEqual(blocked_before["decision"], "continue")
        self.assertIn("mwg: no review record", blocked_before["reason"])
        self.assertEqual(self.repo.hook("stop", compact, host="antigravity"), {})
        blocked_after = self.repo.hook("stop", after, host="antigravity")
        self.assertEqual(blocked_after["decision"], "continue")
        self.assertIn("mwg: no review record", blocked_after["reason"])


if __name__ == "__main__":
    unittest.main()
