import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parents[3] / "plugins/ramtoshiya"
HERMES_CLI = PLUGIN.parent / "ramtoshiya-cc/hermes-learning/hermes-learning"
BINARY = str(PLUGIN / "hooks/ramtoshiya-hooks")
TRAILER = "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
PIP = "pip install requests"
ATTRIBUTED = f"git commit -m 'Subject\n\n{TRAILER}'"
ALLOW = {"decision": "allow"}


def event(command, cwd, name="run_command", **args):
    return {"toolCall": {"id": "call", "name": name, "args": {"CommandLine": command, "WaitMsBeforeAsync": 5000, **args}},
            "stepIdx": 19, "hookEventName": "PreToolUse", "cwd": cwd, "conversationId": "conversation",
            "workspacePaths": [cwd] if cwd else []}


class AntigravityHookTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.project = self.home / "project"
        self.project.mkdir()

    def run_in_plugin(self, command, payload, env=None):
        base_env = {"HOME": str(self.home),
                    "XDG_CONFIG_HOME": str(self.home / "xdg-config"),
                    "XDG_STATE_HOME": str(self.home / "xdg-state"),
                    "TMPDIR": str(self.home / "tmp")}
        (self.home / "tmp").mkdir(exist_ok=True)
        if env:
            base_env.update(env)
        return subprocess.run(command, input=payload if isinstance(payload, str) else json.dumps(payload), text=True,
                              capture_output=True, cwd=PLUGIN, env=base_env)

    def answer(self, hook, payload):
        result = self.run_in_plugin([BINARY, "antigravity", hook], payload)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def claude_reason(self, hook, command):
        payload = {"tool_name": "Bash", "cwd": str(self.project), "tool_input": {"command": command}}
        result = self.run_in_plugin([BINARY, hook], payload)
        return json.loads(result.stdout)["hookSpecificOutput"]["permissionDecisionReason"]

    def test_denies_with_the_reason_claude_code_gets(self):
        for hook, command in [("guard", PIP), ("commit-trailer", ATTRIBUTED)]:
            with self.subTest(hook=hook):
                self.assertEqual(self.answer(hook, event(command, str(self.project))),
                                 {"decision": "deny", "reason": self.claude_reason(hook, command)})

    def test_allows_clean_commands_and_other_tools(self):
        for hook in ["guard", "commit-trailer"]:
            for payload in [event("git status", str(self.project)),
                            event(PIP, str(self.project), name="view_file"),
                            event(ATTRIBUTED, str(self.project), name="view_file")]:
                with self.subTest(hook=hook, payload=payload):
                    self.assertEqual(self.answer(hook, payload), ALLOW)

    def test_reads_the_command_directory(self):
        other = self.home / "other"
        other.mkdir()
        (other / "message.txt").write_text(TRAILER)
        (self.home / "at-home.txt").write_text(TRAILER)
        for payload in [event("git commit -F message.txt", str(other)),
                        event("git commit -F message.txt", str(self.project), Cwd=str(other)),
                        event("git commit -F at-home.txt", "")]:
            with self.subTest(payload=payload):
                self.assertEqual(self.answer("commit-trailer", payload)["decision"], "deny")

    def test_unreadable_input_denies_only_in_the_package_guard(self):
        unnamed = event(PIP, str(self.project))
        del unnamed["toolCall"]["name"]
        renamed = event(PIP, str(self.project))
        renamed["toolCall"]["args"] = {"Command": PIP}
        for payload in ["not json", "null", {}, unnamed, renamed, event(["pip"], str(self.project))]:
            with self.subTest(payload=payload):
                denied = self.answer("guard", payload)
                self.assertEqual(denied["decision"], "deny")
                self.assertIn("could not verify", denied["reason"])
                self.assertEqual(self.answer("commit-trailer", payload), ALLOW)

    def test_rejects_hooks_antigravity_does_not_have(self):
        for names in [["module-hint"], ["prose-hint"], ["context-budget"], ["unknown"], []]:
            with self.subTest(names=names):
                result = self.run_in_plugin([BINARY, "antigravity", *names], event("git status", str(self.project)))
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertIn("unknown subcommand", result.stderr)

    def session_start(self, content=None):
        claude = self.home / ".claude"
        claude.mkdir(exist_ok=True)
        if content is not None:
            (claude / "CLAUDE.md").write_bytes(content)
        payload = {"hookEventName": "SessionStart", "cwd": str(self.project), "conversationId": "conversation",
                   "modelName": "model", "lastUserInput": "hello"}
        result = self.run_in_plugin([BINARY, "antigravity", "session-start"], payload)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_session_start_injects_the_instructions_file_whole(self):
        for text in ["Rule one\n", "x" * 500_000 + "\n", "quote \" backslash \\ ünï 日本語 \U0001f600\n"]:
            with self.subTest(size=len(text)):
                answer = json.loads(self.session_start(text.encode()))
                self.assertEqual(answer, {"injectSteps": [{"systemMessage": {"systemMessage": text}}]})

    def test_session_start_without_usable_instructions_answers_with_an_empty_object(self):
        self.assertEqual(self.session_start(), "{}\n")
        for content in [b"", b"\n \t\n"]:
            with self.subTest(content=content):
                self.assertEqual(self.session_start(content), "{}\n")
        (self.home / ".claude/CLAUDE.md").unlink()
        (self.home / ".claude/CLAUDE.md").mkdir()
        self.assertEqual(self.session_start(), "{}\n")

    def test_session_start_keeps_bytes_that_are_not_utf8_valid_json(self):
        answer = json.loads(self.session_start(b"before \xff\xfe after\n"))
        self.assertEqual(answer["injectSteps"][0]["systemMessage"]["systemMessage"], "before \ufffd\ufffd after\n")

    def test_session_start_reads_the_home_the_process_runs_with(self):
        self.session_start(b"mine\n")
        other = self.home / "other"
        other.mkdir()
        result = subprocess.run([BINARY, "antigravity", "session-start"], input="{}", text=True, capture_output=True,
                                cwd=PLUGIN, env={"HOME": str(other)})
        self.assertEqual(result.stdout, "{}\n")

    def test_registered_session_start_command_injects(self):
        registered = json.loads((PLUGIN / "hooks.json").read_text())["ramtoshiya"]["SessionStart"]
        self.assertEqual([hook["type"] for hook in registered], ["command"])
        self.session_start(b"from the file\n")
        result = self.run_in_plugin(["sh", "-c", registered[0]["command"]], {"hookEventName": "SessionStart"})
        self.assertEqual(json.loads(result.stdout)["injectSteps"][0]["systemMessage"]["systemMessage"], "from the file\n")

    def test_registered_commands_block_what_the_guards_block(self):
        groups = json.loads((PLUGIN / "hooks.json").read_text())
        commands = [hook["command"] for group in groups.values() for entry in group["PreToolUse"]
                    if re.fullmatch(entry["matcher"], "run_command") for hook in entry["hooks"]
                    if "ramtoshiya-hooks" in hook["command"]]
        for command in [PIP, ATTRIBUTED]:
            decisions = []
            for registered in commands:
                result = self.run_in_plugin(["sh", "-c", registered], event(command, str(self.project)))
                self.assertEqual(result.returncode, 0, f"{registered}: {result.stderr}")
                decisions.append(json.loads(result.stdout)["decision"])
            with self.subTest(command=command):
                self.assertIn("deny", decisions)

    def _ag_paths(self, conv="conv-1"):
        artifact = self.home / "artifacts" / conv
        artifact.mkdir(parents=True, exist_ok=True)
        transcript = artifact / "transcript.jsonl"
        return artifact, transcript

    def _append_jsonl(self, path, *entries):
        with path.open("a") as stream:
            for entry in entries:
                stream.write(json.dumps(entry) + "\n")

    def _pre_invocation(self, transcript, artifact, conv="conv-1", invocation_num=0, last_user_input="", env=None):
        payload = {"hookEventName": "PreInvocation", "conversationId": conv, "cwd": str(self.project),
                   "transcriptPath": str(transcript), "artifactDirectoryPath": str(artifact),
                   "invocationNum": invocation_num, "initialNumSteps": 0, "lastUserInput": last_user_input}
        result = self.run_in_plugin([BINARY, "antigravity", "pre-invocation"], payload, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(result.stdout)
        return [step["systemMessage"]["systemMessage"] for step in data.get("injectSteps", [])]

    def _post_tool_use(self, name, args, artifact, conv="conv-1", error=""):
        payload = {"hookEventName": "PostToolUse", "conversationId": conv, "cwd": str(self.project),
                   "artifactDirectoryPath": str(artifact), "toolCall": {"id": "c1", "name": name, "args": args}}
        if error:
            payload["error"] = error
        result = self.run_in_plugin([BINARY, "antigravity", "post-tool-use"], payload)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {})

    def _make_pstack(self, root):
        (root / ".claude-plugin").mkdir(parents=True, exist_ok=True)
        (root / ".claude-plugin/plugin.json").write_text(json.dumps({"name": "pstack-mode"}))
        (root / "mode.md").write_text("# Pstack mode\nRoot is {{PLUGIN_ROOT}}\n")
        return root

    def _write_budget(self, window=100000):
        cfg = self.home / "xdg-config/ramtoshiya/context-budget.json"
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text(json.dumps({"autoCompactWindow": window}))

    def test_pre_invocation_context_budget_bands_and_checkpoint_reset(self):
        self._write_budget(100000)
        artifact, transcript = self._ag_paths()
        self._append_jsonl(transcript, {"type": "PLANNER_RESPONSE", "step_index": 1,
                                        "input_tokens": 50000, "cache_read_tokens": 23000, "output_tokens": 1000})
        self.assertEqual(self._pre_invocation(transcript, artifact), [])
        self._append_jsonl(transcript, {"type": "PLANNER_RESPONSE", "step_index": 2,
                                        "input_tokens": 50000, "cache_read_tokens": 25000, "output_tokens": 1000})
        msgs = self._pre_invocation(transcript, artifact, invocation_num=1)
        self.assertTrue(any("about 76% of the 100,000-token" in m for m in msgs), msgs)
        self._append_jsonl(transcript, {"type": "PLANNER_RESPONSE", "step_index": 3,
                                        "input_tokens": 50000, "cache_read_tokens": 28000, "output_tokens": 1000})
        self.assertEqual(self._pre_invocation(transcript, artifact, invocation_num=2), [])
        self._append_jsonl(transcript, {"type": "PLANNER_RESPONSE", "step_index": 4,
                                        "input_tokens": 50000, "cache_read_tokens": 30000, "output_tokens": 1000})
        msgs = self._pre_invocation(transcript, artifact, invocation_num=3)
        self.assertTrue(any("about 81%" in m for m in msgs), msgs)
        handoff = self.home / "xdg-state/ramtoshiya/handoff/conv-1.md"
        handoff.parent.mkdir(parents=True, exist_ok=True)
        handoff.write_text("resume here")
        self._append_jsonl(transcript, {"type": "CHECKPOINT", "step_index": 5, "content": "# Resuming"})
        msgs = self._pre_invocation(transcript, artifact, invocation_num=4)
        self.assertTrue(any(str(handoff) in m and "Read it before you continue" in m for m in msgs), msgs)
        self._append_jsonl(transcript, {"type": "PLANNER_RESPONSE", "step_index": 6,
                                        "input_tokens": 50000, "cache_read_tokens": 25000, "output_tokens": 1000})
        msgs = self._pre_invocation(transcript, artifact, invocation_num=5)
        self.assertTrue(any("about 76%" in m for m in msgs), msgs)

    def _hermes_env(self, store, **extra):
        py_dir = os.environ.get("UV_PYTHON_INSTALL_DIR") or subprocess.check_output(
            ["uv", "python", "dir"], text=True).strip()
        cache_dir = os.environ.get("UV_CACHE_DIR") or subprocess.check_output(
            ["uv", "cache", "dir"], text=True).strip()
        return {"PATH": os.environ["PATH"], "UV_PYTHON_INSTALL_DIR": py_dir, "UV_CACHE_DIR": cache_dir,
                "HERMES_LEARNING_HOME": str(store), **extra}

    def test_pre_invocation_reinjects_claude_md_pstack_and_hermes_after_checkpoint(self):
        claude = self.home / ".claude"
        claude.mkdir(exist_ok=True)
        (claude / "CLAUDE.md").write_text("Shared rule alpha\n")
        pstack = self._make_pstack(self.home / "xdg-state/ramtoshiya-agents/sources/ramtoshiya/pstack-mode/abc/plugins/pstack-mode")
        store = self.home / "hermes-store"
        (store / "memories").mkdir(parents=True)
        (store / "memories/MEMORY.md").write_text("Remember omega\n")
        env = self._hermes_env(store)
        artifact, transcript = self._ag_paths("conv-cp")
        msgs = self._pre_invocation(transcript, artifact, conv="conv-cp", invocation_num=0,
                                    last_user_input="/pstack-mode:mode", env=env)
        self.assertTrue(any(f"Root is {pstack}" in m for m in msgs), msgs)
        self._append_jsonl(transcript, {"type": "CHECKPOINT", "step_index": 10, "content": "# Resuming"})
        msgs = self._pre_invocation(transcript, artifact, conv="conv-cp", invocation_num=1, env=env)
        self.assertTrue(any("Shared rule alpha" in m for m in msgs), msgs)
        self.assertTrue(any(f"Root is {pstack}" in m for m in msgs), msgs)
        self.assertTrue(any("Remember omega" in m for m in msgs), msgs)
        self.assertTrue(any(str(HERMES_CLI) in m and "run_command" in m for m in msgs), msgs)

    def test_pstack_activation_forms_and_turn_check(self):
        pstack_skills = self.home / "xdg-state/ramtoshiya-agents/sources/ramtoshiya/pstack-mode/s1/plugins/pstack-mode"
        self._make_pstack(pstack_skills)
        skills_json = self.home / "xdg-state/ramtoshiya-agents/antigravity/skills.json"
        skills_json.parent.mkdir(parents=True, exist_ok=True)
        skills_json.write_text(json.dumps({"entries": [{"path": str(pstack_skills / "skills/architect")}]}))
        cases = [
            ("slash", "/pstack-mode:mode"),
            ("bare", "/mode\nfix tests"),
            ("relayed", "[xy message from thread:thr_1]\n\n/pstack-mode:mode"),
            ("brief", f"<USER_REQUEST>\n<system_instructions>\nnoise\n</system_instructions>Read `{pstack_skills}/mode.md` first.\n</USER_REQUEST>"),
        ]
        for label, prompt in cases:
            with self.subTest(label=label):
                artifact, transcript = self._ag_paths(f"conv-{label}")
                msgs = self._pre_invocation(transcript, artifact, conv=f"conv-{label}",
                                            invocation_num=0, last_user_input=prompt)
                self.assertTrue(any(f"Root is {pstack_skills}" in m for m in msgs), msgs)
                self.assertEqual(self._pre_invocation(transcript, artifact, conv=f"conv-{label}",
                                                      invocation_num=1, last_user_input=prompt), [])
                later = self._pre_invocation(transcript, artifact, conv=f"conv-{label}",
                                             invocation_num=0, last_user_input="next task")
                self.assertTrue(any("[pstack-mode turn check]" in m and str(pstack_skills) in m for m in later), later)

    def test_prose_hint_queues_on_all_edit_tools_and_drains_on_pre_invocation(self):
        target = str(self.project / "AGENTS.md")
        cases = [
            ("edit_file", {"Path": target, "Target": "old", "Replacement": "new rule"}),
            ("edit_file", {"Path": target, "Edits": [{"Target": "a", "Replacement": "b rule"}]}),
            ("write_file", {"Path": target, "Content": "written rule"}),
            ("replace_file_content", {"TargetFile": target, "TargetContent": "old", "ReplacementContent": "replaced"}),
            ("multi_replace_file_content", {"TargetFile": target, "ReplacementChunks": [{"TargetContent": "x", "ReplacementContent": "chunk"}]}),
            ("write_to_file", {"TargetFile": target, "CodeContent": "code rule"}),
        ]
        for idx, (tool, args) in enumerate(cases):
            with self.subTest(tool=tool, idx=idx):
                artifact, transcript = self._ag_paths(f"conv-prose-{idx}")
                self._post_tool_use(tool, args, artifact, conv=f"conv-prose-{idx}", error="failed")
                self.assertEqual(self._pre_invocation(transcript, artifact, conv=f"conv-prose-{idx}"), [])
                self._post_tool_use(tool, args, artifact, conv=f"conv-prose-{idx}")
                msgs = self._pre_invocation(transcript, artifact, conv=f"conv-prose-{idx}")
                self.assertTrue(any("You added lines to the agent instructions" in m and target in m for m in msgs), msgs)
                self.assertEqual(self._pre_invocation(transcript, artifact, conv=f"conv-prose-{idx}"), [])

    def test_module_hint_scans_generic_and_truncated_full_transcript(self):
        artifact, transcript = self._ag_paths("conv-mod")
        self._append_jsonl(transcript,
                           {"type": "GENERIC", "step_index": 2, "content": "ModuleNotFoundError: No module named 'yaml'"})
        msgs = self._pre_invocation(transcript, artifact, conv="conv-mod", invocation_num=1)
        self.assertTrue(any("yaml" in m and "uv run --with" in m for m in msgs), msgs)
        self.assertEqual(self._pre_invocation(transcript, artifact, conv="conv-mod", invocation_num=2), [])
        full = artifact / "transcript_full.jsonl"
        self._append_jsonl(full, {"type": "GENERIC", "step_index": 5,
                                  "content": "ModuleNotFoundError: No module named 'tomlkit'"})
        self._append_jsonl(transcript, {"type": "GENERIC", "step_index": 5, "truncated_fields": ["content"],
                                        "content": "truncated preview"})
        msgs = self._pre_invocation(transcript, artifact, conv="conv-mod", invocation_num=3)
        self.assertTrue(any("tomlkit" in m for m in msgs), msgs)

    def test_pre_invocation_drains_ui_lenses_pending_notes(self):
        artifact, transcript = self._ag_paths("conv/ui:1")
        ui_state = self.home / "tmp/ui-lenses/conv_ui_1.json"
        ui_state.parent.mkdir(parents=True, exist_ok=True)
        ui_state.write_text(json.dumps({"repos": {}, "hinted": [], "pending": ["UI lens note one"]}))
        msgs = self._pre_invocation(transcript, artifact, conv="conv/ui:1")
        self.assertEqual(msgs, ["UI lens note one"])
        self.assertEqual(json.loads(ui_state.read_text())["pending"], [])
        self.assertEqual(self._pre_invocation(transcript, artifact, conv="conv/ui:1"), [])

    def test_session_start_injects_hermes_with_role_rules(self):
        claude = self.home / ".claude"
        claude.mkdir(exist_ok=True)
        (claude / "CLAUDE.md").write_text("Base prefs\n")
        store = self.home / "hermes-store"
        (store / "memories").mkdir(parents=True)
        (store / "memories/USER.md").write_text("Prefers concise output.\n")
        skills = store / "skills/dev/sample"
        skills.mkdir(parents=True)
        (skills / "SKILL.md").write_text("---\nname: sample\ndescription: test\n---\n")
        payload = {"hookEventName": "SessionStart", "cwd": str(self.project), "conversationId": "c-hermes"}
        solo = self.run_in_plugin([BINARY, "antigravity", "session-start"], payload,
                                  env=self._hermes_env(store))
        self.assertEqual(solo.returncode, 0, solo.stderr)
        solo_msgs = [s["systemMessage"]["systemMessage"] for s in json.loads(solo.stdout)["injectSteps"]]
        self.assertIn("Base prefs\n", solo_msgs)
        self.assertTrue(any("Prefers concise output." in m and str(HERMES_CLI) in m and "run_command" in m for m in solo_msgs), solo_msgs)
        self.assertTrue((store / "claude-skills-plugin/skills/sample").is_symlink())
        child = self.run_in_plugin([BINARY, "antigravity", "session-start"], payload,
                                   env=self._hermes_env(store, TOOL_PARENT_THREAD_ID="thr_parent"))
        child_msgs = [s["systemMessage"]["systemMessage"] for s in json.loads(child.stdout)["injectSteps"]]
        self.assertTrue(any("Learning proposals" in m for m in child_msgs), child_msgs)

    def test_hooks_json_registers_all_antigravity_events(self):
        spec = json.loads((PLUGIN / "hooks.json").read_text())["ramtoshiya"]
        for event_name in ("PreToolUse", "PostToolUse", "SessionStart", "PreInvocation", "Stop"):
            self.assertIn(event_name, spec)


if __name__ == "__main__":
    unittest.main()
