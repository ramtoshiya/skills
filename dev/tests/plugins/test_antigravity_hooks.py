import json
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parents[3] / "plugins/ramtoshiya"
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

    def run_in_plugin(self, command, payload):
        return subprocess.run(command, input=payload if isinstance(payload, str) else json.dumps(payload), text=True,
                              capture_output=True, cwd=PLUGIN, env={"HOME": str(self.home)})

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
                    if re.fullmatch(entry["matcher"], "run_command") for hook in entry["hooks"]]
        for command in [PIP, ATTRIBUTED]:
            decisions = []
            for registered in commands:
                result = self.run_in_plugin(["sh", "-c", registered], event(command, str(self.project)))
                self.assertEqual(result.returncode, 0, f"{registered}: {result.stderr}")
                decisions.append(json.loads(result.stdout)["decision"])
            with self.subTest(command=command):
                self.assertIn("deny", decisions)


if __name__ == "__main__":
    unittest.main()
