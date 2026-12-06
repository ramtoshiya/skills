import json
from pathlib import Path
import subprocess
import unittest

HOOK = [str(Path(__file__).resolve().parents[3] / "plugins/ramtoshiya/hooks/ramtoshiya-hooks"), "prose-hint"]


def run_hook(payload):
    result = subprocess.run(HOOK, input=payload, text=True, capture_output=True, check=True)
    return json.loads(result.stdout)["hookSpecificOutput"] if result.stdout else None


def hint(tool, tool_input):
    return run_hook(json.dumps({"hook_event_name": "PostToolUse", "tool_name": tool, "tool_input": tool_input}))


def edit(path, old, new):
    return {"file_path": path, "old_string": old, "new_string": new}


def write(path, content="x\n"):
    return {"file_path": path, "content": content}


def note(path):
    return {
        "hookEventName": "PostToolUse",
        "additionalContext": f"You added lines to the agent instructions in {path}. "
        "Agents can skip or forget prose, so for each added line: delete it if code, a type, a lint, a test, "
        "or a check already makes it hold, or if it only tells an incident, a date, or a measurement. "
        "If a tool fix, a lint or check whose error names the fix, a type, a test, or a shared helper can make "
        "the line unnecessary, make that change and delete the line. Keep a line only for judgement that nothing can check.",
    }


class ProseHintTests(unittest.TestCase):
    def test_an_edit_that_adds_a_line_gets_the_note(self):
        self.assertEqual(hint("Edit", edit("/repo/.claude/rules/x.md", "keep\n", "keep\nnew rule\n")), note("/repo/.claude/rules/x.md"))

    def test_deleting_reordering_blank_or_indent_only_edits_add_nothing(self):
        for old, new in (("a\nb\nc\n", "a\nc\n"), ("a\nb\nc\n", "c\nb\na\n"), ("a\n", "a\n\n\n"), ("- a\n", "  - a\n")):
            self.assertIsNone(hint("Edit", edit("/repo/AGENTS.md", old, new)), (old, new))

    def test_an_edit_of_a_code_file_adds_nothing(self):
        self.assertIsNone(hint("Edit", edit("/repo/main.go", "a\n", "a\nb\n")))

    def test_a_write_gets_the_note_only_with_content(self):
        self.assertEqual(hint("Write", write("/repo/CLAUDE.md", "# Rules\n")), note("/repo/CLAUDE.md"))
        self.assertIsNone(hint("Write", write("/repo/CLAUDE.md", " \n")))

    def test_a_multi_edit_gets_the_note_when_any_edit_adds_a_line(self):
        path = "/repo/.agents/notes.md"
        adds = [{"old_string": "a\nb\n", "new_string": "a\n"}, {"old_string": "x\n", "new_string": "x\ny\n"}]
        removes = [{"old_string": "a\nb\n", "new_string": "a\n"}, {"old_string": "x\ny\n", "new_string": "y\n"}]
        self.assertEqual(hint("MultiEdit", {"file_path": path, "edits": adds}), note(path))
        self.assertIsNone(hint("MultiEdit", {"file_path": path, "edits": removes}))

    def test_agent_instruction_paths(self):
        for path in ("/r/AGENTS.md", "/r/CLAUDE.md", "/r/CLAUDE.local.md", "AGENTS.md", "/r/pkg/sub/CLAUDE.md",
                     "/r/.claude/rules/x.md", "/r/.claude/rules/a/b.md", "/r/.claude/skills/s/SKILL.md",
                     "/r/.agents/x.md", "/r/.agents/skills/s/SKILL.md", "/r/.cursor/rules/x.mdc"):
            self.assertEqual(hint("Write", write(path)), note(path))
        for path in ("/r/README.md", "/r/docs/decisions/2026-12-06-x.md", "/r/plugins/ramtoshiya/skills/s/SKILL.md",
                     "/r/.claude/settings.json", "/r/rules/x.md", "/r/.cursor/mcp.json", "/r/MYAGENTS.md",
                     "/r/AGENTS.md.bak", "/r/claude/rules/x.md", "/r/skills/x.md", ""):
            self.assertIsNone(hint("Write", write(path)), path)

    def test_other_tools_and_unreadable_input_add_nothing(self):
        self.assertIsNone(hint("Bash", {"command": "ls", "file_path": "/r/AGENTS.md", "content": "x"}))
        self.assertIsNone(run_hook("not json"))
        self.assertIsNone(run_hook(json.dumps({"tool_name": "Edit", "tool_input": "x"})))


if __name__ == "__main__":
    unittest.main()
